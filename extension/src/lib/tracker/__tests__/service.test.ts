import { createHash } from 'node:crypto';
import type { TrackerClient } from '../client';
import { OFFLINE_MESSAGE } from '../client';
import type { ExecInput, ExecResult } from '../fill';
import { LOST_REPLY_MESSAGE } from '../execute';
import {
  NO_CONFIRMATION_MESSAGE,
  TRACKER_PORT,
  createTrackerService,
  type TrackerServiceDeps,
} from '../service';
import { TRACKER_TABS_KEY, sessionTabStore } from '../tab-state';
import type { PacketMatch, TrackerError, TrackerResult } from '../types';
import type { PageCheck } from '@/lib/submit/page-check';
import { STOP_MESSAGES } from '../auto-submit';
import match200 from './fixtures/match-200.json';
import matchApproved200 from './fixtures/match-approved-200.json';
import claim200 from './fixtures/claim-200.json';
import ambiguous409 from './fixtures/ambiguous-409.json';
import profileFixture from './fixtures/profile.json';
import submitted200 from './fixtures/submitted-200.json';
import submittedAgain200 from './fixtures/submitted-again-200.json';

const ID = 'abcdefghijklmnopabcdefghijklmnop';
const BASE = `chrome-extension://${ID}/`;
const PANEL: chrome.runtime.MessageSender = { id: ID, url: `${BASE}sidepanel.html` };
const CONTENT: chrome.runtime.MessageSender = {
  id: ID,
  url: 'https://evil.example/',
  tab: { id: 3 } as chrome.tabs.Tab,
  frameId: 0,
};
const TOKEN = 'T'.repeat(43);
const TAB_URL = 'https://job-boards.greenhouse.io/example-research/jobs/1234500001';
const TAB = { id: 5, url: TAB_URL } as chrome.tabs.Tab;
const BYTES = new TextEncoder().encode('%PDF-1.4 test');
const SHA = createHash('sha256').update(BYTES).digest('hex');

const ok = <T>(data: T): TrackerResult<T> => ({ ok: true, data });
const err = (
  kind: TrackerError['kind'],
  status: number,
  code: string,
  message = code,
  data?: unknown,
) => ({ ok: false, kind, status, code, message, ...(data ? { data } : {}) }) as TrackerError;

function matchFixture(): PacketMatch {
  const m = structuredClone(match200) as unknown as PacketMatch;
  m.packet.resume.sha256 = SHA;
  return m;
}

function fakeClient() {
  return {
    getProfile: vi.fn(async () => ok(profileFixture)),
    matchPacket: vi.fn(async () => ok(matchFixture())),
    getResume: vi.fn(async () => ok({ bytes: BYTES, sha256Header: SHA, filename: 'resume.pdf' })),
    postPrefilled: vi.fn(async () =>
      ok({ packet_id: 12, status: 'prefilled', prefilled_at: 'x', runs: 1 }),
    ),
    claim: vi.fn(async () => ok(claim200.data)),
    postSubmitted: vi.fn(async () => ok(submitted200)),
  };
}

function fakeArea() {
  const data: Record<string, unknown> = {};
  return {
    data,
    get: vi.fn(async (k: string) => ({ [k]: data[k] })),
    set: vi.fn(async (items: Record<string, unknown>) => void Object.assign(data, items)),
    remove: vi.fn(async (k: string) => void delete data[k]),
  };
}

const EXEC_OK: ExecResult = {
  result: { filled: 1, failed: 0, skipped: 1, total: 2 },
  logs: [
    { field: 'First Name', value: 'Jordan', status: 'filled', category: 'firstName' },
    { field: 'Secret field', value: '', status: 'skipped', skipReason: 'hidden' },
  ],
  pageUrl: TAB_URL,
  error: null,
};

function setup(over: Partial<TrackerServiceDeps> = {}) {
  const client = fakeClient();
  const area = fakeArea();
  let token: string | null = TOKEN;
  const deps: TrackerServiceDeps = {
    extensionBase: BASE,
    runtimeId: ID,
    hasTokenEntry: vi.fn(async () => token !== null),
    loadToken: vi.fn(async () => token),
    saveToken: vi.fn(async (t: string) => {
      if (t.trim().length < 32) throw new Error('That does not look like a tracker token.');
      token = t.trim();
    }),
    clearToken: vi.fn(async () => {
      token = null;
    }),
    makeClient: vi.fn(() => client as unknown as TrackerClient),
    activeTab: vi.fn(async () => TAB),
    execute: vi.fn(async (_input: ExecInput) => EXEC_OK),
    runFill: vi.fn(async () => {}),
    store: sessionTabStore(area),
    ...over,
  };
  const service = createTrackerService(deps);
  const port = {
    name: TRACKER_PORT,
    sender: PANEL,
    postMessage: vi.fn(),
    disconnect: vi.fn(),
    onDisconnect: { addListener: vi.fn() },
  };
  return {
    client,
    area,
    deps,
    service,
    port,
    setToken: (t: string | null) => (token = t),
    send: (message: unknown, sender = PANEL) => service.handleMessage(message, sender),
  };
}

describe('tracker service: sender and payload checks', () => {
  it.each([
    { type: 'TRACKER_MODE' },
    { type: 'TRACKER_LOOKUP' },
    { type: 'TRACKER_PICK', packetId: 12 },
    { type: 'TRACKER_SUBMITTED', packetId: 12 },
    { type: 'TRACKER_TEST' },
    { type: 'TRACKER_TOKEN_SET', token: TOKEN },
    { type: 'TRACKER_TOKEN_CLEAR' },
    { type: 'TRACKER_AUTO_SUBMIT', packetId: 12 },
    { type: 'TRACKER_AUTO_CANCEL', packetId: 12 },
  ])('$type from a content script is refused and does nothing', async (message) => {
    const t = setup();
    expect(await t.send(message, CONTENT)).toEqual({ ok: false, error: 'forbidden' });
    expect(t.deps.saveToken).not.toHaveBeenCalled();
    expect(t.deps.clearToken).not.toHaveBeenCalled();
    expect(t.deps.loadToken).not.toHaveBeenCalled();
    expect(t.deps.runFill).not.toHaveBeenCalled();
    expect(t.client.postSubmitted).not.toHaveBeenCalled();
    expect(t.client.claim).not.toHaveBeenCalled();
  });

  it.each([
    { type: 'TRACKER_AUTO_SUBMIT', packetId: '12' },
    { type: 'TRACKER_AUTO_SUBMIT' },
    { type: 'TRACKER_AUTO_CANCEL', packetId: 0 },
    { type: 'TRACKER_AUTO_SUBMIT', packetId: 12, frameId: 0 },
    { type: 'TRACKER_PICK', packetId: '12' },
    { type: 'TRACKER_PICK', packetId: -1 },
    { type: 'TRACKER_PICK', packetId: 1.5 },
    { type: 'TRACKER_PICK' },
    { type: 'TRACKER_SUBMITTED', packetId: 12, url: 'https://evil.example/' },
    { type: 'TRACKER_SUBMITTED', packetId: 12, path: '/packets/1/submitted' },
    { type: 'TRACKER_TOKEN_SET', token: 42 },
    { type: 'TRACKER_TOKEN_SET', token: 'x'.repeat(5000) },
    { type: 'TRACKER_LOOKUP', url: 'https://other.example/' },
    { type: 'TRACKER_NOPE' },
  ])('invalid payload %j is refused', async (message) => {
    const t = setup();
    expect(await t.send(message)).toEqual({ ok: false, error: 'invalid message' });
    expect(t.deps.runFill).not.toHaveBeenCalled();
    expect(t.client.postSubmitted).not.toHaveBeenCalled();
    expect(t.deps.saveToken).not.toHaveBeenCalled();
  });

  it('non-tracker messages are left to upstream routing', () => {
    const t = setup();
    expect(t.send({ type: 'TRIGGER_FILL' })).toBeNull();
    expect(t.send({ type: 'ML_STATUS', status: 'ready' })).toBeNull();
    expect(t.send(null)).toBeNull();
  });

  it('the tracker port is accepted only from an extension page', () => {
    const t = setup();
    const evil = { ...t.port, sender: CONTENT, disconnect: vi.fn(), postMessage: vi.fn() };
    expect(t.service.connectPort(evil as unknown as chrome.runtime.Port)).toBe(true);
    expect(evil.disconnect).toHaveBeenCalled();
    expect(t.service.connectPort(t.port as unknown as chrome.runtime.Port)).toBe(true);
    expect(t.port.disconnect).not.toHaveBeenCalled();
    expect(t.service.connectPort({ name: 'sidepanel' } as chrome.runtime.Port)).toBe(false);
  });
});

describe('tracker service: lookup', () => {
  it('mode is off without a token entry', async () => {
    const t = setup();
    t.setToken(null);
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toEqual({ mode: 'off' });
    expect(await t.send({ type: 'TRACKER_MODE' })).toEqual({ mode: 'off' });
  });

  it('a stored but unusable token keeps tracker mode on and blocks (fail closed)', async () => {
    const t = setup({ hasTokenEntry: vi.fn(async () => true), loadToken: vi.fn(async () => null) });
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      mode: 'on',
      view: { state: 'blocked', reason: 'no-token' },
    });
  });

  it('matched, then filled from the session record after a fill', async () => {
    const t = setup();
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      mode: 'on',
      tabId: 5,
      view: { state: 'matched', packet: { id: 12 }, unmatched: [], submitHint: false },
    });
    await t.service.fillTab(TAB);
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      view: {
        state: 'filled',
        packet: { id: 12 },
        unmatched: [{ label: 'Secret field', reason: 'hidden' }],
      },
    });
  });

  it('offline blocks with the offline message', async () => {
    const t = setup();
    t.client.matchPacket.mockResolvedValueOnce(
      err('offline', 0, 'offline', OFFLINE_MESSAGE) as never,
    );
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      view: { state: 'blocked', reason: 'offline', message: OFFLINE_MESSAGE },
    });
  });

  it('ambiguous lists candidates', async () => {
    const t = setup();
    t.client.matchPacket.mockResolvedValueOnce(
      err('conflict', 409, 'ambiguous_match', '2', ambiguous409.data) as never,
    );
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      view: { state: 'ambiguous', candidates: [{ packet_id: 12 }, { packet_id: 15 }] },
    });
  });
});

describe('tracker service: fill', () => {
  it('blocked: nothing executes, the failure reaches the fill bar, the panel gets the state', async () => {
    const t = setup();
    t.service.connectPort(t.port as unknown as chrome.runtime.Port);
    t.client.matchPacket.mockResolvedValueOnce(
      err('conflict', 409, 'profile_not_approved') as never,
    );
    const res = await t.service.fillTab(TAB);
    expect(t.deps.execute).not.toHaveBeenCalled();
    expect(res.error).toBe('profile.yaml is not approved yet; nothing was filled.');
    expect(res.result.failure?.message).toBe(res.error);
    expect(t.port.postMessage).toHaveBeenCalledWith({
      type: 'TRACKER_STATE',
      tabId: 5,
      view: expect.objectContaining({ state: 'blocked', reason: 'profile-not-approved' }),
    });
  });

  it('no token: nothing is requested', async () => {
    const t = setup({ hasTokenEntry: vi.fn(async () => true), loadToken: vi.fn(async () => null) });
    const res = await t.service.fillTab(TAB);
    expect(res.error).toBe('Paste the tracker token in Settings to use packets.');
    expect(t.deps.makeClient).not.toHaveBeenCalled();
  });

  it('filled: the panel gets the report without exec logs; the input carries no token', async () => {
    const t = setup();
    t.service.connectPort(t.port as unknown as chrome.runtime.Port);
    const res = await t.service.fillTab(TAB, 12);
    expect(res).toEqual(EXEC_OK);
    expect(t.client.matchPacket).toHaveBeenCalledWith(TAB_URL, 12);
    const input = vi.mocked(t.deps.execute).mock.calls[0]![0];
    expect(JSON.stringify(input)).not.toContain(TOKEN);
    const pushed = t.port.postMessage.mock.calls.at(-1)![0];
    expect(pushed).toMatchObject({ type: 'TRACKER_STATE', tabId: 5, view: { state: 'filled' } });
    expect(JSON.stringify(pushed)).not.toContain('"logs"');
    expect(t.area.data[TRACKER_TABS_KEY]).toMatchObject({ '5': { packet: { id: 12 } } });
  });

  it('guessed: fills from the on-device classifier are listed for review (F3), labels only', async () => {
    const t = setup();
    t.service.connectPort(t.port as unknown as chrome.runtime.Port);
    vi.mocked(t.deps.execute).mockResolvedValueOnce({
      ...EXEC_OK,
      logs: [
        ...EXEC_OK.logs,
        {
          field: 'Legal name',
          value: 'Jordan Example',
          status: 'filled',
          category: 'fullName',
          source: 'ml',
        },
      ],
    });
    await t.service.fillTab(TAB, 12);
    const pushed = t.port.postMessage.mock.calls.at(-1)![0];
    expect(pushed).toMatchObject({ view: { state: 'filled', guessed: ['Legal name'] } });
    expect(JSON.stringify(pushed)).not.toContain('Jordan Example');
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      view: { state: 'filled', guessed: ['Legal name'] },
    });
  });

  it('guessed is empty when nothing came from the classifier', async () => {
    const t = setup();
    t.service.connectPort(t.port as unknown as chrome.runtime.Port);
    await t.service.fillTab(TAB, 12);
    expect(t.port.postMessage.mock.calls.at(-1)![0]).toMatchObject({ view: { guessed: [] } });
  });

  it('TRACKER_PICK runs the fill with the picked packet and answers with the view', async () => {
    const t = setup();
    t.deps.runFill = vi.fn(async (packetId?: number) => {
      await t.service.fillTab(TAB, packetId);
    });
    const service = createTrackerService(t.deps);
    const reply = await service.handleMessage({ type: 'TRACKER_PICK', packetId: 12 }, PANEL);
    expect(t.deps.runFill).toHaveBeenCalledWith(12);
    expect(reply).toMatchObject({ mode: 'on', tabId: 5, view: { state: 'filled' } });
  });
});

describe('tracker service: submit', () => {
  it('a double click causes one POST', async () => {
    const t = setup();
    let release!: () => void;
    t.client.postSubmitted.mockImplementationOnce(
      () => new Promise((r) => (release = () => r(ok(submitted200)))),
    );
    const a = t.send({ type: 'TRACKER_SUBMITTED', packetId: 12 });
    const b = t.send({ type: 'TRACKER_SUBMITTED', packetId: 12 });
    await vi.waitFor(() => expect(release).toBeTypeOf('function'));
    release();
    const [ra, rb] = await Promise.all([a, b]);
    expect(t.client.postSubmitted).toHaveBeenCalledTimes(1);
    expect(t.client.postSubmitted).toHaveBeenCalledWith(12, TAB_URL, 'manual');
    expect(ra).toEqual(rb);
    expect(ra).toMatchObject({ ok: true, message: 'Logged as submitted (application #7).' });
  });

  it('already submitted is success too', async () => {
    const t = setup();
    t.client.postSubmitted.mockResolvedValueOnce(ok(submittedAgain200));
    expect(await t.send({ type: 'TRACKER_SUBMITTED', packetId: 12 })).toMatchObject({
      ok: true,
      message: 'Logged as submitted (application #7).',
    });
  });

  it('a refused submit says so and is not success', async () => {
    const t = setup();
    t.client.postSubmitted.mockResolvedValueOnce(
      err('conflict', 409, 'resume_sha_mismatch', 'frozen resume changed on disk') as never,
    );
    const reply = (await t.send({ type: 'TRACKER_SUBMITTED', packetId: 12 })) as {
      ok: boolean;
      message: string;
    };
    expect(reply.ok).toBe(false);
    expect(reply.message).toMatch(/frozen resume changed on disk/);
  });

  it('a confirmation URL only highlights the button and never POSTs', async () => {
    const t = setup();
    t.service.connectPort(t.port as unknown as chrome.runtime.Port);
    await t.service.fillTab(TAB);
    await t.service.onNavigation({ tabId: 5, frameId: 0, url: `${TAB_URL}/confirmation` });
    expect(t.port.postMessage).toHaveBeenCalledWith({ type: 'TRACKER_SUBMIT_HINT', tabId: 5 });
    expect(t.client.postSubmitted).not.toHaveBeenCalled();
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({ view: { submitHint: true } });
  });

  it('navigation on a tab without a tracker fill does nothing', async () => {
    const t = setup();
    t.service.connectPort(t.port as unknown as chrome.runtime.Port);
    await t.service.onNavigation({ tabId: 9, frameId: 0, url: 'https://x.example/thank-you' });
    expect(t.port.postMessage).not.toHaveBeenCalled();
  });

  it('closing the tab forgets its record', async () => {
    const t = setup();
    await t.service.fillTab(TAB);
    await t.service.onTabRemoved(5);
    expect(t.area.data[TRACKER_TABS_KEY]).toEqual({});
  });
});

describe('tracker service: token and test connection', () => {
  it('TOKEN_SET saves through the service worker and never echoes the token', async () => {
    const t = setup();
    t.setToken(null);
    t.service.connectPort(t.port as unknown as chrome.runtime.Port);
    const reply = await t.send({ type: 'TRACKER_TOKEN_SET', token: `  ${TOKEN}  ` });
    expect(t.deps.saveToken).toHaveBeenCalledWith(`  ${TOKEN}  `);
    expect(reply).toEqual({ ok: true });
    expect(t.port.postMessage).toHaveBeenCalledWith({ type: 'TRACKER_MODE', mode: 'on' });
  });

  it('a bad token is refused with words and without the token', async () => {
    const t = setup();
    const reply = (await t.send({ type: 'TRACKER_TOKEN_SET', token: 'short-secret' })) as {
      ok: boolean;
      message: string;
    };
    expect(reply.ok).toBe(false);
    expect(reply.message).not.toContain('short-secret');
  });

  it('TOKEN_CLEAR clears the token and the tab records', async () => {
    const t = setup();
    await t.service.fillTab(TAB);
    t.service.connectPort(t.port as unknown as chrome.runtime.Port);
    expect(await t.send({ type: 'TRACKER_TOKEN_CLEAR' })).toEqual({ ok: true });
    expect(t.deps.clearToken).toHaveBeenCalled();
    expect(t.area.data[TRACKER_TABS_KEY]).toBeUndefined();
    expect(t.port.postMessage).toHaveBeenCalledWith({ type: 'TRACKER_MODE', mode: 'off' });
  });

  it.each([
    [ok(profileFixture), { ok: true, tokenAccepted: true, message: 'Connected; profile approved' }],
    [
      err('unauthorized', 401, 'unauthorized'),
      {
        ok: false,
        tokenAccepted: false,
        message:
          "The tracker rejected the token. Copy it again from me/.autofill_token (not the tracker's Settings page).",
      },
    ],
    [
      err('conflict', 409, 'profile_not_approved'),
      {
        ok: false,
        tokenAccepted: true,
        message: 'Token accepted. profile.yaml is not approved yet; nothing was filled.',
      },
    ],
    [
      err('offline', 0, 'offline', OFFLINE_MESSAGE),
      { ok: false, tokenAccepted: false, message: OFFLINE_MESSAGE },
    ],
  ])('TRACKER_TEST calls GET /profile (%#)', async (answer, expected) => {
    const t = setup();
    t.client.getProfile.mockResolvedValueOnce(answer as never);
    expect(await t.send({ type: 'TRACKER_TEST' })).toEqual(expected);
    expect(t.client.getProfile).toHaveBeenCalledTimes(1);
  });

  it('TRACKER_TEST without a token', async () => {
    const t = setup();
    t.setToken(null);
    expect(await t.send({ type: 'TRACKER_TEST' })).toEqual({
      ok: false,
      tokenAccepted: false,
      message: 'Paste the tracker token in Settings to use packets.',
    });
  });
});

/**
 * After a fill, the card and the "I submitted this" button stay on the pages where
 * they are needed (Lever /thanks, Workday post-submit, employer-hosted gh_jid pages),
 * with a URL-sensitive fake tracker.
 */
describe('tracker service: the fill record outlives the match', () => {
  const THANKS = 'https://jobs.lever.co/acme/0b3e4c1a-1111-2222-3333-444455556666/thanks';
  const LEVER = 'https://jobs.lever.co/acme/0b3e4c1a-1111-2222-3333-444455556666/apply';
  const GH_JID = 'https://www.example.test/careers/jobs?gh_jid=1234500001';
  const one = { candidates: [ambiguous409.data.candidates[0]] };

  /** The tracker as contract §3.2/§6 would answer for these URLs. */
  function urlAwareTracker(t: ReturnType<typeof setup>, opts: { submitted?: boolean } = {}) {
    t.client.matchPacket.mockImplementation((async (url: string, packetId?: number) => {
      if (url === LEVER) {
        return opts.submitted
          ? err('not_found', 404, 'no_open_packet', 'packet #12 for this page is submitted')
          : ok(matchFixture());
      }
      if (url === GH_JID) {
        return packetId === 12
          ? ok(matchFixture())
          : err('conflict', 409, 'ambiguous_match', '1', one);
      }
      return err('not_found', 404, 'no_packet');
    }) as never);
  }
  const at = (t: ReturnType<typeof setup>, url: string) =>
    vi.mocked(t.deps.activeTab).mockResolvedValue({ id: 5, url } as chrome.tabs.Tab);

  it('Lever /thanks: the card and button stay and the submit hint shows', async () => {
    const t = setup();
    urlAwareTracker(t);
    t.service.connectPort(t.port as unknown as chrome.runtime.Port);
    await t.service.fillTab({ id: 5, url: LEVER });
    await t.service.onNavigation({ tabId: 5, frameId: 0, url: THANKS });
    at(t, THANKS);
    const reply = await t.send({ type: 'TRACKER_LOOKUP' });
    expect(reply).toMatchObject({
      mode: 'on',
      tabId: 5,
      view: { state: 'filled', packet: { id: 12 }, submitHint: true },
    });
    expect(t.client.postSubmitted).not.toHaveBeenCalled();
  });

  it('after "I submitted this", no_open_packet still shows the submitted card', async () => {
    const t = setup();
    urlAwareTracker(t);
    await t.service.fillTab({ id: 5, url: LEVER });
    at(t, LEVER);
    await t.send({ type: 'TRACKER_SUBMITTED', packetId: 12 });
    urlAwareTracker(t, { submitted: true });
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      view: { state: 'submitted', message: 'Logged as submitted (application #7).' },
    });
  });

  it('gh_jid single candidate: after a pick, a refresh shows the card, not a second picker', async () => {
    const t = setup();
    urlAwareTracker(t);
    at(t, GH_JID);
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      view: { state: 'ambiguous', candidates: [{ packet_id: 12 }] },
    });
    t.deps.runFill = vi.fn(async (packetId?: number) => {
      await service.fillTab({ id: 5, url: GH_JID }, packetId);
    });
    const service = createTrackerService(t.deps);
    await service.handleMessage({ type: 'TRACKER_PICK', packetId: 12 }, PANEL);
    const reply = await service.handleMessage({ type: 'TRACKER_LOOKUP' }, PANEL);
    expect(reply).toMatchObject({ view: { state: 'filled', packet: { id: 12 } } });
    expect(t.deps.runFill).toHaveBeenCalledTimes(1);
  });

  it('gh_jid: pressing Fill again reuses the filled packet instead of asking again', async () => {
    const t = setup();
    urlAwareTracker(t);
    await t.service.fillTab({ id: 5, url: GH_JID }, 12);
    const res = await t.service.fillTab({ id: 5, url: GH_JID });
    expect(res.error).toBeNull();
    expect(t.client.matchPacket).toHaveBeenLastCalledWith(GH_JID, 12);
    expect(t.deps.execute).toHaveBeenCalledTimes(2);
  });

  it('Fill on /thanks fills nothing and keeps the card', async () => {
    const t = setup();
    urlAwareTracker(t);
    t.service.connectPort(t.port as unknown as chrome.runtime.Port);
    await t.service.fillTab({ id: 5, url: LEVER });
    const res = await t.service.fillTab({ id: 5, url: THANKS });
    expect(res.error).toBe('No packet for this page. Nothing was filled.');
    expect(t.deps.execute).toHaveBeenCalledTimes(1);
    expect(t.port.postMessage.mock.calls.at(-1)![0]).toMatchObject({
      type: 'TRACKER_STATE',
      view: { state: 'filled', packet: { id: 12 } },
    });
  });

  it('another site in the same tab does not inherit the record', async () => {
    const t = setup();
    urlAwareTracker(t);
    await t.service.fillTab({ id: 5, url: LEVER });
    at(t, 'https://other.example/jobs/1');
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      view: { state: 'blocked', reason: 'no-packet' },
    });
  });

  it('an ambiguous match that does not name the filled packet still shows the picker', async () => {
    const t = setup();
    urlAwareTracker(t);
    await t.service.fillTab({ id: 5, url: GH_JID }, 12);
    t.client.matchPacket.mockResolvedValueOnce(
      err('conflict', 409, 'ambiguous_match', '1', {
        candidates: [ambiguous409.data.candidates[1]],
      }) as never,
    );
    at(t, GH_JID);
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      view: { state: 'ambiguous' },
    });
  });
});

describe('tracker service: lost FILL reply', () => {
  it('the panel says the report was lost, and no leftovers list is claimed', async () => {
    const lost: ExecResult = {
      result: { filled: 0, failed: 0, skipped: 0, total: 0 },
      logs: [],
      pageUrl: TAB_URL,
      error: LOST_REPLY_MESSAGE,
      lostReply: true,
    };
    const t = setup({ execute: vi.fn(async () => lost) });
    t.service.connectPort(t.port as unknown as chrome.runtime.Port);
    const res = await t.service.fillTab(TAB);
    expect(res.lostReply).toBe(true);
    expect(t.client.postPrefilled).toHaveBeenCalledTimes(1);
    expect(t.port.postMessage.mock.calls.at(-1)![0]).toMatchObject({
      view: { state: 'filled', replyLost: true, message: LOST_REPLY_MESSAGE, unmatched: [] },
    });
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      view: { state: 'filled', replyLost: true, message: LOST_REPLY_MESSAGE },
    });
  });

  it('the executor gets the packet binding', async () => {
    const t = setup();
    await t.service.fillTab(TAB);
    expect(vi.mocked(t.deps.execute).mock.calls[0]![1]).toEqual({
      id: 5,
      url: TAB_URL,
      binding: {
        applyUrl: 'https://job-boards.greenhouse.io/example-research/jobs/1234500001',
        ats: 'greenhouse',
      },
    });
  });
});

/**
 * The fill record is bound to the packet's posting, not to the site.
 * Lever, Greenhouse and Ashby host every employer on one origin.
 */
describe('tracker service: the fill record is scoped to the posting', () => {
  const ACME = 'https://jobs.lever.co/acme/0b3e4c1a-1111-2222-3333-444455556666';
  const BETA_THANKS = 'https://jobs.lever.co/betacorp/9f9f9f9f-1111-2222-3333-444455556666/thanks';
  const GH = 'https://job-boards.greenhouse.io/example-research/jobs/1234500001';
  const WD =
    'https://example.wd1.myworkdayjobs.com/en-US/Site/job/Springfield/Senior-Analyst_26-0001';

  /** Only the filled page itself matches; everything else is no_packet. */
  function tracker(t: ReturnType<typeof setup>, filled: string) {
    t.client.matchPacket.mockImplementation((async (url: string) =>
      url === filled ? ok(matchFixture()) : err('not_found', 404, 'no_packet')) as never);
  }
  const at = (t: ReturnType<typeof setup>, url: string) =>
    vi.mocked(t.deps.activeTab).mockResolvedValue({ id: 5, url } as chrome.tabs.Tab);

  it("probe: another employer's /thanks on jobs.lever.co shows no card, hint or button", async () => {
    const t = setup();
    tracker(t, `${ACME}/apply`);
    t.service.connectPort(t.port as unknown as chrome.runtime.Port);
    await t.service.fillTab({ id: 5, url: `${ACME}/apply` });
    t.port.postMessage.mockClear();
    await t.service.onNavigation({ tabId: 5, frameId: 0, url: BETA_THANKS });
    expect(t.port.postMessage).not.toHaveBeenCalled();
    at(t, BETA_THANKS);
    const reply = (await t.send({ type: 'TRACKER_LOOKUP' })) as { view: Record<string, unknown> };
    expect(reply.view).toMatchObject({ state: 'blocked', reason: 'no-packet', submitHint: false });
    expect(reply.view.packet).toBeUndefined();
  });

  it('Fill on that page pushes no card either', async () => {
    const t = setup();
    tracker(t, `${ACME}/apply`);
    t.service.connectPort(t.port as unknown as chrome.runtime.Port);
    await t.service.fillTab({ id: 5, url: `${ACME}/apply` });
    await t.service.fillTab({ id: 5, url: BETA_THANKS });
    expect(t.port.postMessage.mock.calls.at(-1)![0]).toMatchObject({
      type: 'TRACKER_STATE',
      view: { state: 'blocked', reason: 'no-packet' },
    });
  });

  it('the same packet on Lever /<co>/<uuid>/thanks keeps the card and the hint', async () => {
    const t = setup();
    tracker(t, `${ACME}/apply`);
    await t.service.fillTab({ id: 5, url: `${ACME}/apply` });
    await t.service.onNavigation({ tabId: 5, frameId: 0, url: `${ACME}/thanks` });
    at(t, `${ACME}/thanks`);
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      view: { state: 'filled', packet: { id: 12 }, submitHint: true },
    });
  });

  it('Greenhouse: another board on job-boards.greenhouse.io shows no card', async () => {
    const t = setup();
    tracker(t, GH);
    await t.service.fillTab({ id: 5, url: GH });
    const other = 'https://job-boards.greenhouse.io/otherco/jobs/123/confirmation';
    await t.service.onNavigation({ tabId: 5, frameId: 0, url: other });
    at(t, other);
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({ view: { state: 'blocked' } });
    at(t, `${GH}/confirmation`);
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      view: { state: 'filled', packet: { id: 12 } },
    });
  });

  it('Workday: another requisition on the same tenant shows no card; the same one does', async () => {
    const t = setup();
    tracker(t, WD);
    await t.service.fillTab({ id: 5, url: WD });
    at(
      t,
      'https://example.wd1.myworkdayjobs.com/en-US/Site/job/Springfield/Other_26-9999/apply/thank-you',
    );
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({ view: { state: 'blocked' } });
    at(t, `${WD}/apply/thank-you`);
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({ view: { state: 'filled' } });
  });

  it('a picker that names the packet on another posting is still a picker', async () => {
    const t = setup();
    tracker(t, `${ACME}/apply`);
    await t.service.fillTab({ id: 5, url: `${ACME}/apply` });
    const one = { candidates: [ambiguous409.data.candidates[0]] };
    t.client.matchPacket.mockResolvedValue(
      err('conflict', 409, 'ambiguous_match', '1', one) as never,
    );
    at(t, 'https://jobs.lever.co/betacorp/9f9f9f9f-1111-2222-3333-444455556666/apply');
    expect(await t.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      view: { state: 'ambiguous' },
    });
    const res = await t.service.fillTab({
      id: 5,
      url: 'https://jobs.lever.co/betacorp/9f9f9f9f-1111-2222-3333-444455556666/apply',
    });
    expect(res.error).toMatch(/Pick the packet for this page/);
    expect(t.deps.execute).toHaveBeenCalledTimes(1);
  });
});

/**
 * Auto-submit (contract §9 "Auto-submit (kit-1.4)"): the side panel's TRACKER_AUTO_SUBMIT
 * after the countdown runs check → decide → claim → press; a confirmation page within
 * 30 s logs `mode: auto`. Mocked client, executor and chrome.tabs.sendMessage.
 */
describe('tracker service: auto submit', () => {
  const DOC = 'DOC-1';
  const RESUME = JSON.stringify({ name: 'resume.pdf', type: 'application/pdf', data: 'x' });
  const EXEC_AUTO: ExecResult = {
    result: { filled: 2, failed: 0, skipped: 0, total: 2 },
    logs: [
      {
        field: 'First Name',
        value: 'Jordan',
        status: 'filled',
        category: 'firstName',
        source: 'static-map',
      },
      {
        field: 'Resume/CV',
        value: RESUME,
        status: 'filled',
        category: 'resume',
        source: 'static-map',
      },
    ],
    pageUrl: TAB_URL,
    error: null,
    frame: { frameId: 0, documentId: DOC },
  };
  const CLEAN: PageCheck = {
    captcha: false,
    required: [
      { label: 'first name', empty: false },
      { label: 'resumecv', empty: false },
    ],
    attestations: [],
    submitControls: 1,
  };
  const CONFIRM = `${TAB_URL}/confirmation`;

  function approvedMatch(): PacketMatch {
    const m = structuredClone(matchApproved200) as unknown as PacketMatch;
    m.packet.resume.sha256 = SHA;
    return m;
  }

  const MAY_HAVE_PRESSED = 'PURA may have pressed Submit. Waiting for the confirmation page…';

  function auto(
    opts: {
      check?: unknown;
      press?: unknown;
      documentId?: string;
      /** Runs while the page check is in flight (the run is in progress). */
      duringCheck?: () => Promise<void>;
      /** Runs after SUBMIT_PRESS reached the page, before its reply is handled. */
      duringPress?: () => Promise<void>;
      pressThrows?: boolean;
    } = {},
  ) {
    let clock = 1_000_000;
    const t = setup({ execute: vi.fn(async () => EXEC_AUTO), now: () => clock });
    t.client.matchPacket.mockResolvedValue(ok(approvedMatch()));
    const order: string[] = [];
    t.client.claim.mockImplementation(async () => {
      order.push('claim');
      return ok(claim200.data);
    });
    const sendMessage = vi.fn(async (_tabId: number, msg: { type: string }, _opts: unknown) => {
      order.push(msg.type);
      if (msg.type === 'SUBMIT_CHECK') {
        await opts.duringCheck?.();
        return opts.check ?? CLEAN;
      }
      if (msg.type === 'SUBMIT_PRESS') {
        await opts.duringPress?.();
        if (opts.pressThrows)
          throw new Error('The message port closed before a response was received.');
        return opts.press ?? { pressed: true };
      }
      return undefined;
    });
    const getFrame = vi.fn(async () => ({ documentId: opts.documentId ?? DOC }));
    const base = (globalThis as unknown as { chrome: typeof chrome }).chrome;
    vi.stubGlobal('chrome', {
      ...base,
      tabs: { ...base.tabs, sendMessage },
      webNavigation: { getFrame },
    });
    t.service.connectPort(t.port as unknown as chrome.runtime.Port);
    const lastView = () =>
      (
        t.port.postMessage.mock.calls.filter(([m]) => m.type === 'TRACKER_STATE').at(-1)![0] as {
          view: Record<string, unknown> & { auto?: Record<string, unknown> };
        }
      ).view;
    return {
      ...t,
      order,
      sendMessage,
      getFrame,
      lastView,
      tick: (ms: number) => (clock += ms),
      panelFill: () => t.service.fillTab(TAB, undefined, undefined, { fromPanel: true }),
      go: () => t.send({ type: 'TRACKER_AUTO_SUBMIT', packetId: 12 }),
    };
  }

  const pressed = (a: ReturnType<typeof auto>) =>
    a.sendMessage.mock.calls.filter(([, m]) => m.type === 'SUBMIT_PRESS');

  afterEach(() => vi.unstubAllGlobals());

  it('a panel fill of an approved packet is eligible, with the 10 s countdown', async () => {
    const a = auto();
    await a.panelFill();
    expect(a.lastView().auto).toEqual({ eligible: true, delayMs: 10_000 });
    expect(a.client.claim).not.toHaveBeenCalled();
    expect(a.sendMessage).not.toHaveBeenCalled();
    expect(await a.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      view: { state: 'filled', auto: { eligible: true, delayMs: 10_000 } },
    });
  });

  it('auto submit: clean page → claim once, then SUBMIT_PRESS once, in that order', async () => {
    const a = auto();
    await a.panelFill();
    const reply = await a.go();
    expect(reply).toMatchObject({ ok: true });
    expect(a.order).toEqual(['SUBMIT_CHECK', 'claim', 'SUBMIT_PRESS']);
    expect(a.client.claim).toHaveBeenCalledTimes(1);
    expect(a.client.claim).toHaveBeenCalledWith(12);
    expect(a.getFrame).toHaveBeenCalledWith({ tabId: 5, frameId: 0 });
    for (const [tabId, , options] of a.sendMessage.mock.calls) {
      expect(tabId).toBe(5);
      expect(options).toEqual({ frameId: 0, documentId: DOC });
    }
    expect(pressed(a)).toHaveLength(1);
    expect(a.lastView().auto).toMatchObject({ state: 'clicked', message: MAY_HAVE_PRESSED });
    expect(a.client.postSubmitted).not.toHaveBeenCalled();
  });

  it('R12: claim already_claimed → stop already-claimed, no press', async () => {
    const a = auto();
    a.client.claim.mockResolvedValueOnce(ok({ ...claim200.data, already_claimed: true }));
    await a.panelFill();
    expect(await a.go()).toMatchObject({ ok: false });
    expect(a.client.claim).toHaveBeenCalledTimes(1);
    expect(pressed(a)).toEqual([]);
    expect(a.lastView().auto).toMatchObject({
      state: 'stopped',
      message:
        'PURA already pressed Submit for this packet. Check the form and submit it yourself.',
    });
  });

  it('R13: the run is persisted from its start; a refresh during it shows no countdown', async () => {
    let during: unknown;
    const a = auto({
      duringCheck: async () => {
        during = await a.send({ type: 'TRACKER_LOOKUP' });
      },
    });
    await a.panelFill();
    await a.go();
    expect(during).toMatchObject({
      view: {
        state: 'filled',
        auto: { eligible: false, state: 'running', message: 'PURA is checking the page…' },
      },
    });
  });

  it('R13: clicked is persisted before the press; a confirmation page before the reply auto-logs once', async () => {
    let seen: unknown;
    const a = auto({
      duringPress: async () => {
        seen = await a.send({ type: 'TRACKER_LOOKUP' });
        a.tick(2_000);
        await a.service.onNavigation({ tabId: 5, frameId: 0, url: CONFIRM });
      },
    });
    await a.panelFill();
    await a.go();
    expect(seen).toMatchObject({
      view: { auto: { eligible: false, state: 'clicked', message: MAY_HAVE_PRESSED } },
    });
    expect(a.client.postSubmitted).toHaveBeenCalledTimes(1);
    expect(a.client.postSubmitted).toHaveBeenCalledWith(12, CONFIRM, 'auto');
    expect(a.lastView()).toMatchObject({ state: 'submitted', auto: { state: 'logged' } });
    expect(await a.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      view: { state: 'submitted', submitHint: true, auto: { state: 'logged' } },
    });
  });

  it.each([
    ['a press send error', { pressThrows: true }],
    ['a malformed press reply', { press: { pressed: 'yes' } }],
  ])('R13: %s keeps clicked with the "may have pressed" message', async (_name, opts) => {
    const a = auto(opts);
    await a.panelFill();
    expect(await a.go()).toMatchObject({ ok: true });
    expect(a.client.claim).toHaveBeenCalledTimes(1);
    expect(a.lastView().auto).toMatchObject({ state: 'clicked', message: MAY_HAVE_PRESSED });
    a.tick(3_000);
    await a.service.onNavigation({ tabId: 5, frameId: 0, url: CONFIRM });
    expect(a.client.postSubmitted).toHaveBeenCalledWith(12, CONFIRM, 'auto');
  });

  it('Cancel while the page is being checked stops the run before the claim', async () => {
    const a = auto({
      duringCheck: async () => {
        expect(await a.send({ type: 'TRACKER_AUTO_CANCEL', packetId: 12 })).toMatchObject({
          ok: true,
        });
      },
    });
    await a.panelFill();
    await a.go();
    expect(a.client.claim).not.toHaveBeenCalled();
    expect(pressed(a)).toEqual([]);
    expect(a.lastView().auto).toMatchObject({ message: STOP_MESSAGES.cancelled });
  });

  it('a second TRACKER_AUTO_SUBMIT for the same fill presses nothing more', async () => {
    const a = auto();
    await a.panelFill();
    await Promise.all([a.go(), a.go()]);
    await a.go();
    expect(a.client.claim).toHaveBeenCalledTimes(1);
    expect(pressed(a)).toHaveLength(1);
  });

  it('auto submit: stop before claim (CAPTCHA)', async () => {
    const a = auto({ check: { ...CLEAN, captcha: true } });
    await a.panelFill();
    expect(await a.go()).toMatchObject({ ok: false });
    expect(a.client.claim).not.toHaveBeenCalled();
    expect(pressed(a)).toEqual([]);
    expect(a.lastView().auto).toMatchObject({
      state: 'stopped',
      message: STOP_MESSAGES.captcha,
    });
    expect(await a.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      view: { auto: { eligible: false, state: 'stopped', message: STOP_MESSAGES.captcha } },
    });
  });

  it('auto submit: claim 409 daily_cap → no press', async () => {
    const a = auto();
    a.client.claim.mockResolvedValueOnce(
      err('conflict', 409, 'daily_cap', 'daily cap reached: 5 of 5 used today') as never,
    );
    await a.panelFill();
    expect(await a.go()).toMatchObject({ ok: false });
    expect(a.client.claim).toHaveBeenCalledTimes(1);
    expect(pressed(a)).toEqual([]);
    expect(a.lastView().auto).toMatchObject({ state: 'stopped', message: STOP_MESSAGES.cap });
  });

  it('auto submit: claim 409 not_approved after a rebuild → no press', async () => {
    const a = auto();
    a.client.claim.mockResolvedValueOnce(err('conflict', 409, 'not_approved') as never);
    await a.panelFill();
    await a.go();
    expect(pressed(a)).toEqual([]);
    expect(a.lastView().auto).toMatchObject({ message: STOP_MESSAGES['not-approved'] });
  });

  it.each([
    ['auto_submit_off', 'off'],
    ['offline', 'tracker'],
  ] as const)('claim %s → stop %s, no press', async (code, stop) => {
    const a = auto();
    a.client.claim.mockResolvedValueOnce(err('conflict', 409, code) as never);
    await a.panelFill();
    await a.go();
    expect(pressed(a)).toEqual([]);
    expect(a.lastView().auto).toMatchObject({ message: STOP_MESSAGES[stop] });
  });

  it('auto submit: page reloaded → no claim, no press', async () => {
    const a = auto({ documentId: 'DOC-2' });
    await a.panelFill();
    await a.go();
    expect(a.client.claim).not.toHaveBeenCalled();
    expect(pressed(a)).toEqual([]);
    expect(a.lastView().auto).toMatchObject({ message: STOP_MESSAGES['page-changed'] });
  });

  it('a SUBMIT_CHECK that cannot reach the frame → page-changed, no claim', async () => {
    const a = auto();
    a.sendMessage.mockRejectedValueOnce(new Error('Invalid document'));
    await a.panelFill();
    await a.go();
    expect(a.client.claim).not.toHaveBeenCalled();
    expect(a.lastView().auto).toMatchObject({ message: STOP_MESSAGES['page-changed'] });
  });

  it('a malformed SUBMIT_CHECK reply → page-changed, no claim', async () => {
    const a = auto({ check: { captcha: 'no' } });
    await a.panelFill();
    await a.go();
    expect(a.client.claim).not.toHaveBeenCalled();
    expect(a.lastView().auto).toMatchObject({ message: STOP_MESSAGES['page-changed'] });
  });

  it('a fill older than 120 s → stale, no claim', async () => {
    const a = auto();
    await a.panelFill();
    a.tick(120_001);
    await a.go();
    expect(a.client.claim).not.toHaveBeenCalled();
    expect(a.lastView().auto).toMatchObject({ message: STOP_MESSAGES.stale });
  });

  it('the page refuses the press after the claim: stop with its reason, the slot stays used', async () => {
    const a = auto({ press: { pressed: false, reason: 'captcha' } });
    await a.panelFill();
    expect(await a.go()).toMatchObject({ ok: false });
    expect(a.client.claim).toHaveBeenCalledTimes(1);
    expect(a.lastView().auto).toMatchObject({ state: 'stopped', message: STOP_MESSAGES.captcha });
  });

  it('auto submit: confirmation within 30 s posts /submitted with mode auto once', async () => {
    const a = auto();
    await a.panelFill();
    await a.go();
    a.tick(5_000);
    await a.service.onNavigation({ tabId: 5, frameId: 0, url: CONFIRM });
    await a.service.onNavigation({ tabId: 5, frameId: 0, url: CONFIRM });
    expect(a.client.postSubmitted).toHaveBeenCalledTimes(1);
    expect(a.client.postSubmitted).toHaveBeenCalledWith(12, CONFIRM, 'auto');
    expect(a.lastView()).toMatchObject({
      state: 'submitted',
      auto: { state: 'logged' },
    });
  });

  it('auto submit: confirmation after 30 s only sets the hint', async () => {
    const a = auto();
    await a.panelFill();
    await a.go();
    a.tick(30_001);
    await a.service.onNavigation({ tabId: 5, frameId: 0, url: CONFIRM });
    expect(a.client.postSubmitted).not.toHaveBeenCalled();
    expect(a.port.postMessage).toHaveBeenCalledWith({ type: 'TRACKER_SUBMIT_HINT', tabId: 5 });
  });

  it('M7-13: a click with no confirmation page after 30 s asks the user to check and confirm', async () => {
    const a = auto();
    await a.panelFill();
    await a.go();
    a.tick(30_000);
    expect(await a.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      view: { auto: { state: 'clicked', message: MAY_HAVE_PRESSED } },
    });
    a.tick(1);
    expect(await a.send({ type: 'TRACKER_LOOKUP' })).toMatchObject({
      view: { state: 'filled', auto: { state: 'clicked', message: NO_CONFIRMATION_MESSAGE } },
    });
    expect(NO_CONFIRMATION_MESSAGE).toBe(
      "No confirmation page within 30 s. Check the employer's site; if the application went through, press I submitted this.",
    );
  });

  it('after a click, "I submitted this" (D5 fallback) posts mode auto', async () => {
    const a = auto();
    await a.panelFill();
    await a.go();
    a.tick(60_000);
    await a.send({ type: 'TRACKER_SUBMITTED', packetId: 12 });
    expect(a.client.postSubmitted).toHaveBeenCalledWith(12, TAB_URL, 'auto');
  });

  it('after a click, "I submitted this" retries once as manual when the claim is gone', async () => {
    const a = auto();
    await a.panelFill();
    await a.go();
    a.client.postSubmitted.mockResolvedValueOnce(
      err('conflict', 409, 'not_claimed', 'packet #12 has no auto-submit claim') as never,
    );
    a.tick(60_000);
    const reply = await a.send({ type: 'TRACKER_SUBMITTED', packetId: 12 });
    expect(a.client.postSubmitted.mock.calls).toEqual([
      [12, TAB_URL, 'auto'],
      [12, TAB_URL, 'manual'],
    ]);
    expect(reply).toMatchObject({ ok: true, applicationId: 7 });
  });

  it('only not_claimed is retried, and only once', async () => {
    const a = auto();
    await a.panelFill();
    await a.go();
    const notClaimed = err('conflict', 409, 'not_claimed') as never;
    a.client.postSubmitted.mockResolvedValueOnce(notClaimed).mockResolvedValueOnce(notClaimed);
    expect(await a.send({ type: 'TRACKER_SUBMITTED', packetId: 12 })).toMatchObject({ ok: false });
    expect(a.client.postSubmitted).toHaveBeenCalledTimes(2);
    a.client.postSubmitted.mockClear();
    a.client.postSubmitted.mockResolvedValueOnce(
      err('conflict', 409, 'resume_sha_mismatch') as never,
    );
    expect(await a.send({ type: 'TRACKER_SUBMITTED', packetId: 12 })).toMatchObject({ ok: false });
    expect(a.client.postSubmitted.mock.calls).toEqual([[12, TAB_URL, 'auto']]);
  });

  it('a manual "I submitted this" refused with not_claimed is not retried', async () => {
    const t = setup();
    t.client.postSubmitted.mockResolvedValueOnce(err('conflict', 409, 'not_claimed') as never);
    expect(await t.send({ type: 'TRACKER_SUBMITTED', packetId: 12 })).toMatchObject({ ok: false });
    expect(t.client.postSubmitted.mock.calls).toEqual([[12, TAB_URL, 'manual']]);
  });

  it('auto submit: from a shortcut fill the view is not eligible', async () => {
    const a = auto();
    await a.service.fillTab(TAB);
    expect(a.lastView().auto).toEqual({ eligible: false, delayMs: 10_000 });
    expect(a.client.claim).not.toHaveBeenCalled();
    expect(a.sendMessage).not.toHaveBeenCalled();
    expect(await a.go()).toEqual({ ok: false });
    expect(a.client.claim).not.toHaveBeenCalled();
    expect(a.sendMessage).not.toHaveBeenCalled();
  });

  it('a packet id that is not the tab record does nothing', async () => {
    const a = auto();
    await a.panelFill();
    expect(await a.send({ type: 'TRACKER_AUTO_SUBMIT', packetId: 99 })).toEqual({ ok: false });
    expect(a.sendMessage).not.toHaveBeenCalled();
    expect(a.client.claim).not.toHaveBeenCalled();
  });

  it('a fill the tracker does not make eligible is not eligible', async () => {
    const a = auto();
    const m = approvedMatch();
    m.automation = { ...m.automation, eligible: false };
    a.client.matchPacket.mockResolvedValue(ok(m));
    await a.panelFill();
    expect(a.lastView().auto).toEqual({ eligible: false, delayMs: 10_000 });
  });

  it('Cancel stops the run: cancelled, and a later TRACKER_AUTO_SUBMIT does nothing', async () => {
    const a = auto();
    await a.panelFill();
    expect(await a.send({ type: 'TRACKER_AUTO_CANCEL', packetId: 12 })).toMatchObject({ ok: true });
    expect(a.lastView().auto).toMatchObject({
      state: 'stopped',
      message: STOP_MESSAGES.cancelled,
    });
    await a.go();
    expect(a.client.claim).not.toHaveBeenCalled();
    expect(a.sendMessage).not.toHaveBeenCalled();
  });

  it('a new fill starts a fresh run', async () => {
    const a = auto();
    await a.panelFill();
    await a.send({ type: 'TRACKER_AUTO_CANCEL', packetId: 12 });
    await a.panelFill();
    expect(a.lastView().auto).toEqual({ eligible: true, delayMs: 10_000 });
  });
});
