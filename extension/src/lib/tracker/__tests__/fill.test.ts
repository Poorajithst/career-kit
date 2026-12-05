import { createHash } from 'node:crypto';
import type { TrackerClient } from '../client';
import { OFFLINE_MESSAGE } from '../client';
import {
  BLOCKED_MESSAGES,
  lookupPacket,
  runTrackerFill,
  type ExecInput,
  type ExecResult,
} from '../fill';
import { buildFillReport } from '../report';
import { TRACKER_FILL_KEYS } from '../to-fill';
import type { PacketMatch, TrackerError, TrackerResult } from '../types';
import type { FieldResult } from '@/lib/autofill/types';
import match200 from './fixtures/match-200.json';
import ambiguous409 from './fixtures/ambiguous-409.json';

const TAB_URL = 'https://job-boards.greenhouse.io/example-research/jobs/1234500001?gh_src=abc';
const BYTES = new TextEncoder().encode('%PDF-1.4 test');
const SHA = createHash('sha256').update(BYTES).digest('hex');

function matchFixture(): PacketMatch {
  const m = structuredClone(match200) as unknown as PacketMatch;
  m.packet.resume.sha256 = SHA;
  return m;
}

const err = (
  kind: TrackerError['kind'],
  status: number,
  code: string,
  message: string,
  data?: unknown,
): TrackerError => ({ ok: false, kind, status, code, message, ...(data ? { data } : {}) });

const LOGS: FieldResult[] = [
  {
    field: 'First Name',
    value: 'Jordan',
    status: 'filled',
    category: 'firstName',
    source: 'static-map',
  },
  {
    field: 'Resume/CV',
    value: 'resume.pdf',
    status: 'filled',
    category: 'resume',
    source: 'static-map',
  },
  {
    field: 'Why Example Research Institute?',
    value: '',
    status: 'skipped',
    skipReason: 'no-value',
  },
  { field: 'Hidden', value: '', status: 'skipped', skipReason: 'hidden' },
] as FieldResult[];

function execOk(logs = LOGS): ExecResult {
  return {
    result: { filled: 2, failed: 0, skipped: 2, total: 4 },
    logs,
    pageUrl: TAB_URL,
    error: null,
  };
}

function fakeClient(over: Partial<Record<keyof TrackerClient, unknown>> = {}) {
  const ok = <T>(data: T): TrackerResult<T> => ({ ok: true, data });
  const client = {
    getProfile: vi.fn(async () => err('server', 500, 'x', 'unused')),
    matchPacket: vi.fn(async () => ok(matchFixture())),
    getResume: vi.fn(async () => ok({ bytes: BYTES, sha256Header: SHA, filename: 'resume.pdf' })),
    postPrefilled: vi.fn(async () =>
      ok({ packet_id: 12, status: 'prefilled' as const, prefilled_at: 'x', runs: 1 }),
    ),
    postSubmitted: vi.fn(async () => err('server', 500, 'x', 'unused')),
  };
  for (const [k, v] of Object.entries(over)) {
    (client as Record<string, unknown>)[k] = vi.fn(async () => v);
  }
  return client as typeof client & TrackerClient;
}

async function run(client: TrackerClient, packetId?: number) {
  const executeFill = vi.fn(async (_input: ExecInput) => execOk());
  const outcome = await runTrackerFill({ client, tabUrl: TAB_URL, packetId, executeFill });
  return { outcome, executeFill };
}

describe('runTrackerFill: blocked, nothing filled', () => {
  it.each([
    ['offline', err('offline', 0, 'offline', OFFLINE_MESSAGE), OFFLINE_MESSAGE],
    [
      'unauthorized',
      err('unauthorized', 401, 'unauthorized', 'send the header'),
      "The tracker rejected the token. Copy it again from me/.autofill_token (not the tracker's Settings page).",
    ],
    [
      'profile-not-approved',
      err('conflict', 409, 'profile_not_approved', 'approve it'),
      'profile.yaml is not approved yet; nothing was filled.',
    ],
    [
      'profile-invalid',
      err('conflict', 409, 'profile_invalid', 'email is missing'),
      'profile.yaml has a problem: email is missing',
    ],
    [
      'no-packet',
      err('not_found', 404, 'no_packet', 'no packet'),
      'No packet for this page. Nothing was filled.',
    ],
    [
      'no-open-packet',
      err('not_found', 404, 'no_open_packet', 'packet #12 for this page is submitted'),
      'packet #12 for this page is submitted. Nothing was filled.',
    ],
  ])('%s', async (reason, error, message) => {
    const client = fakeClient({ matchPacket: error });
    const { outcome, executeFill } = await run(client);
    expect(outcome).toEqual({ kind: 'blocked', reason, message });
    expect(executeFill).not.toHaveBeenCalled();
    expect(client.getResume).not.toHaveBeenCalled();
    expect(client.postPrefilled).not.toHaveBeenCalled();
  });

  it('an off-contract tracker answer blocks as an error', async () => {
    const client = fakeClient({
      matchPacket: err('server', 200, 'invalid_response', 'does not match the contract.'),
    });
    const { outcome, executeFill } = await run(client);
    expect(outcome).toMatchObject({ kind: 'blocked', reason: 'error' });
    expect(executeFill).not.toHaveBeenCalled();
  });

  it('the exact messages table', () => {
    expect(BLOCKED_MESSAGES['no-token']).toBe(
      'Paste the tracker token in Settings to use packets.',
    );
    expect(BLOCKED_MESSAGES['resume-mismatch']).toBe(
      'Resume does not match the packet; nothing was filled.',
    );
    expect(BLOCKED_MESSAGES['resume-missing']).toBe(
      "The packet's resume file is missing; rebuild the packet.",
    );
  });
});

describe('runTrackerFill: ambiguous', () => {
  it('returns candidates on ambiguous, no fill', async () => {
    const client = fakeClient({
      matchPacket: err('conflict', 409, 'ambiguous_match', '2 packets', ambiguous409.data),
    });
    const { outcome, executeFill } = await run(client);
    expect(outcome.kind).toBe('ambiguous');
    if (outcome.kind !== 'ambiguous') return;
    expect(outcome.candidates.map((c) => c.packet_id)).toEqual([12, 15]);
    expect(executeFill).not.toHaveBeenCalled();
    expect(client.postPrefilled).not.toHaveBeenCalled();
  });

  it('a single foreign-host candidate (v1.1) is still a picker', async () => {
    const one = { candidates: [ambiguous409.data.candidates[0]] };
    const client = fakeClient({ matchPacket: err('conflict', 409, 'ambiguous_match', '1', one) });
    const { outcome, executeFill } = await run(client);
    expect(outcome).toMatchObject({ kind: 'ambiguous', candidates: [{ packet_id: 12 }] });
    expect(executeFill).not.toHaveBeenCalled();
  });

  it('packetId is passed to matchPacket on pick', async () => {
    const client = fakeClient();
    await run(client, 12);
    expect(client.matchPacket).toHaveBeenCalledWith(TAB_URL, 12);
  });
});

describe('runTrackerFill: resume checks', () => {
  it('refuses on packet sha mismatch', async () => {
    const m = matchFixture();
    m.packet.resume.sha256 = 'b'.repeat(64);
    const client = fakeClient({ matchPacket: { ok: true, data: m } });
    const { outcome, executeFill } = await run(client);
    expect(outcome).toEqual({
      kind: 'blocked',
      reason: 'resume-mismatch',
      message: 'Resume does not match the packet; nothing was filled.',
    });
    expect(executeFill).not.toHaveBeenCalled();
    expect(client.postPrefilled).not.toHaveBeenCalled();
  });

  it('refuses on header sha mismatch', async () => {
    const client = fakeClient({
      getResume: {
        ok: true,
        data: { bytes: BYTES, sha256Header: 'c'.repeat(64), filename: 'resume.pdf' },
      },
    });
    const { outcome, executeFill } = await run(client);
    expect(outcome).toMatchObject({ kind: 'blocked', reason: 'resume-mismatch' });
    expect(executeFill).not.toHaveBeenCalled();
    expect(client.postPrefilled).not.toHaveBeenCalled();
  });

  it('refuses when the tracker reports 409 resume_sha_mismatch', async () => {
    const client = fakeClient({
      getResume: err('conflict', 409, 'resume_sha_mismatch', 'frozen resume changed'),
    });
    const { outcome, executeFill } = await run(client);
    expect(outcome).toMatchObject({ kind: 'blocked', reason: 'resume-mismatch' });
    expect(executeFill).not.toHaveBeenCalled();
  });

  it('resume_missing blocks with the rebuild message', async () => {
    const client = fakeClient({ getResume: err('not_found', 404, 'resume_missing', 'gone') });
    const { outcome, executeFill } = await run(client);
    expect(outcome).toEqual({
      kind: 'blocked',
      reason: 'resume-missing',
      message: "The packet's resume file is missing; rebuild the packet.",
    });
    expect(executeFill).not.toHaveBeenCalled();
  });

  it('the tracker going down between match and resume blocks as offline', async () => {
    const client = fakeClient({ getResume: err('offline', 0, 'offline', OFFLINE_MESSAGE) });
    const { outcome } = await run(client);
    expect(outcome).toEqual({ kind: 'blocked', reason: 'offline', message: OFFLINE_MESSAGE });
  });
});

describe('runTrackerFill: fill', () => {
  it('happy path', async () => {
    const client = fakeClient();
    const { outcome, executeFill } = await run(client);
    expect(executeFill).toHaveBeenCalledTimes(1);
    const input = executeFill.mock.calls[0]![0];
    expect(input.strict).toBe(true);
    expect(JSON.parse(input.fillMap.resume!).name).toBe('resume.pdf');
    expect(JSON.parse(input.fillMap.resume!).data).toBe(
      `data:application/pdf;base64,${btoa('%PDF-1.4 test')}`,
    );
    for (const key of Object.keys(input.fillMap)) expect(TRACKER_FILL_KEYS).toContain(key);
    expect(input.fillMap.firstName).toBe('Jordan');
    expect(input.fillMap).not.toHaveProperty('hearAbout');
    expect(input.answerBank).toEqual([
      { question: 'are you open to working in-person', answer: 'Yes' },
    ]);
    expect(input.profileData).toMatchObject({
      linkedin: 'https://linkedin.example.org/in/jordan-example',
      github: '',
      languages: [],
    });
    expect(client.postPrefilled).toHaveBeenCalledTimes(1);
    expect(client.postPrefilled).toHaveBeenCalledWith(12, buildFillReport(LOGS, TAB_URL));
    expect(outcome).toMatchObject({ kind: 'filled', reportSaved: true, packet: { id: 12 } });
    if (outcome.kind === 'filled') {
      expect(outcome.automation).toEqual(match200.automation);
      expect(outcome.report.unmatched.map((u) => u.reason)).toEqual(['no-value', 'hidden']);
    }
  });

  it('report post failure still returns filled with reportSaved false', async () => {
    const client = fakeClient({ postPrefilled: err('validation', 400, 'validation', 'bad') });
    const { outcome } = await run(client);
    expect(outcome).toMatchObject({ kind: 'filled', reportSaved: false });
  });

  it('a fill that never reached the form posts no report', async () => {
    const client = fakeClient();
    const executeFill = vi.fn(async () => ({
      result: { filled: 0, failed: 0, skipped: 0, total: 0 },
      logs: [],
      pageUrl: TAB_URL,
      error: 'No application form found',
    }));
    const outcome = await runTrackerFill({ client, tabUrl: TAB_URL, executeFill });
    expect(outcome).toEqual({
      kind: 'blocked',
      reason: 'error',
      message: 'No application form found',
    });
    expect(client.postPrefilled).not.toHaveBeenCalled();
  });

  it('match data PURA cannot use blocks as profile-invalid', async () => {
    const m = matchFixture();
    (m.profile as { workExperience: unknown }).workExperience = 'not a list';
    const client = fakeClient({ matchPacket: { ok: true, data: m } });
    const { outcome, executeFill } = await run(client);
    expect(outcome).toMatchObject({ kind: 'blocked', reason: 'profile-invalid' });
    if (outcome.kind === 'blocked')
      expect(outcome.message).toMatch(/^profile\.yaml has a problem: /);
    expect(executeFill).not.toHaveBeenCalled();
  });

  it('a thrown executeFill blocks with an error and posts nothing', async () => {
    const client = fakeClient();
    const executeFill = vi.fn(async () => {
      throw new Error('boom');
    });
    const outcome = await runTrackerFill({ client, tabUrl: TAB_URL, executeFill });
    expect(outcome).toMatchObject({ kind: 'blocked', reason: 'error' });
    expect(client.postPrefilled).not.toHaveBeenCalled();
  });
});

describe('lookupPacket', () => {
  it('matched', async () => {
    const r = await lookupPacket(fakeClient(), TAB_URL);
    expect(r).toMatchObject({
      kind: 'matched',
      packet: { id: 12, employer: 'Example Research Institute' },
    });
  });

  it('ambiguous', async () => {
    const client = fakeClient({
      matchPacket: err('conflict', 409, 'ambiguous_match', '2', ambiguous409.data),
    });
    expect((await lookupPacket(client, TAB_URL)).kind).toBe('ambiguous');
  });

  it('blocked, and never downloads the resume', async () => {
    const client = fakeClient({ matchPacket: err('unauthorized', 401, 'unauthorized', 'x') });
    expect(await lookupPacket(client, TAB_URL)).toMatchObject({
      kind: 'blocked',
      reason: 'unauthorized',
    });
    expect(client.getResume).not.toHaveBeenCalled();
  });

  it('a page the client refuses to match (not http) is "no packet"', async () => {
    const client = fakeClient({ matchPacket: err('validation', 0, 'validation', 'Only http(s)') });
    expect(await lookupPacket(client, 'chrome://newtab')).toMatchObject({
      kind: 'blocked',
      reason: 'no-packet',
    });
  });
});

describe('runTrackerFill: lost FILL reply', () => {
  it('records the run with a "fill report lost" item and reports a lost reply', async () => {
    const client = fakeClient();
    const executeFill = vi.fn(async () => ({
      result: { filled: 0, failed: 0, skipped: 0, total: 0 },
      logs: [],
      pageUrl: TAB_URL,
      error:
        'Fill was sent but the page did not report back; check every field and fill blanks yourself',
      lostReply: true as const,
    }));
    const outcome = await runTrackerFill({ client, tabUrl: TAB_URL, executeFill });
    expect(client.postPrefilled).toHaveBeenCalledWith(12, {
      url: TAB_URL,
      filled: [],
      unmatched: [{ label: 'fill report lost', category: null, reason: 'element-error' }],
    });
    expect(outcome).toMatchObject({ kind: 'filled', replyLost: true, reportSaved: true });
  });

  it('executeFill receives the packet binding (apply_url and ats)', async () => {
    const client = fakeClient();
    const executeFill = vi.fn(async (_i: ExecInput, _p: unknown) => execOk());
    await runTrackerFill({ client, tabUrl: TAB_URL, executeFill });
    expect(executeFill.mock.calls[0]![1]).toMatchObject({
      id: 12,
      apply_url: 'https://job-boards.greenhouse.io/example-research/jobs/1234500001',
      ats: 'greenhouse',
    });
  });
});
