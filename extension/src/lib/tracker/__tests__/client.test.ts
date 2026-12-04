/* global RequestInit */
import {
  OFFLINE_MESSAGE,
  TRACKER_BASE,
  ambiguousCandidates,
  createTrackerClient,
  type FetchLike,
} from '../client';
import type { FillReport } from '../types';
import { matchSchema, prefilledAckSchema } from '../schemas';
import { enterServiceWorker, leaveServiceWorker } from './sw-context';
import match200 from './fixtures/match-200.json';
import matchApproved200 from './fixtures/match-approved-200.json';
import claim200 from './fixtures/claim-200.json';
import claimCap409 from './fixtures/claim-cap-409.json';
import profileFixture from './fixtures/profile.json';
import ambiguous409 from './fixtures/ambiguous-409.json';
import prefilledRequest from './fixtures/prefilled-request.json';
import submitted200 from './fixtures/submitted-200.json';
import submittedAgain200 from './fixtures/submitted-again-200.json';

const TOKEN = 'a'.repeat(43);
const TAB_URL = 'https://job-boards.greenhouse.io/example-research/jobs/1234500001?gh_src=abc#app';
const RESUME = new TextEncoder().encode('%PDF-1.4 test');

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

const ok = (data: unknown) => json(200, { ok: true, data, error: null });
const fail = (status: number, code: string, message: string, data: unknown = null) =>
  json(status, { ok: false, data, error: { code, message } });

type Call = [string, RequestInit];

function fakeFetch(...responses: (Response | Error)[]) {
  const fn = vi.fn<FetchLike>();
  for (const r of responses) {
    if (r instanceof Error) fn.mockRejectedValueOnce(r);
    else fn.mockResolvedValueOnce(r);
  }
  return fn;
}

function onlyCall(fn: ReturnType<typeof fakeFetch>): Call {
  expect(fn).toHaveBeenCalledTimes(1);
  return fn.mock.calls[0] as Call;
}

const allCalls: Call[] = [];
function client(fn: ReturnType<typeof fakeFetch>) {
  const wrapped: FetchLike = async (url, init) => {
    allCalls.push([url, init]);
    return fn(url, init);
  };
  return createTrackerClient(TOKEN, wrapped);
}

beforeEach(() => enterServiceWorker());
afterEach(() => leaveServiceWorker());

describe('tracker client: service worker only', () => {
  it('refuses to run outside the service worker', () => {
    leaveServiceWorker();
    expect(() => createTrackerClient(TOKEN, fakeFetch())).toThrow(/service worker/);
  });

  it('refuses an empty or malformed token', () => {
    expect(() => createTrackerClient('', fakeFetch())).toThrow(/token/);
    expect(() => createTrackerClient('short', fakeFetch())).toThrow(/token/);
    expect(() => createTrackerClient('a'.repeat(40) + '\n', fakeFetch())).toThrow(/token/);
  });
});

describe('tracker client: requests', () => {
  it('matchPacket encodes url and sends bearer without cookies', async () => {
    const fn = fakeFetch(ok(match200));
    await client(fn).matchPacket(TAB_URL);
    const [url, init] = onlyCall(fn);
    expect(url).toBe(`${TRACKER_BASE}/packets/match?url=${encodeURIComponent(TAB_URL)}`);
    const headers = init.headers as Record<string, string>;
    expect(headers.Authorization).toBe('Bearer ' + TOKEN);
    expect(headers.Accept).toBe('application/json');
    expect(init.credentials).toBe('omit');
    expect(init.cache).toBe('no-store');
    expect(init.redirect).toBe('error');
    expect(init.method).toBe('GET');
    expect(init.signal).toBeInstanceOf(AbortSignal);
    expect(headers['Content-Type']).toBeUndefined();
  });

  it('matchPacket with packetId appends &packet_id=12', async () => {
    const fn = fakeFetch(ok(match200));
    await client(fn).matchPacket(TAB_URL, 12);
    const [url] = onlyCall(fn);
    expect(url).toBe(
      `${TRACKER_BASE}/packets/match?url=${encodeURIComponent(TAB_URL)}&packet_id=12`,
    );
  });

  it('rejects a packet id that is not a positive integer without calling the tracker', async () => {
    const fn = fakeFetch();
    const c = client(fn);
    for (const bad of [0, -1, 1.5, Number.NaN, 2 ** 60]) {
      const r = await c.matchPacket(TAB_URL, bad);
      expect(r.ok).toBe(false);
      if (!r.ok) expect(r.kind).toBe('validation');
      expect((await c.getResume(bad)).ok).toBe(false);
      expect((await c.postSubmitted(bad)).ok).toBe(false);
    }
    expect(fn).not.toHaveBeenCalled();
  });

  it('rejects a non-http tab url without calling the tracker', async () => {
    const fn = fakeFetch();
    const r = await client(fn).matchPacket('javascript:alert(1)');
    expect(r.ok).toBe(false);
    expect(fn).not.toHaveBeenCalled();
  });

  it('getProfile returns the profile fixture', async () => {
    const fn = fakeFetch(ok(profileFixture));
    const r = await client(fn).getProfile();
    expect(onlyCall(fn)[0]).toBe(`${TRACKER_BASE}/profile`);
    expect(r).toEqual({ ok: true, data: profileFixture });
  });

  it('postPrefilled sends the report as JSON', async () => {
    const fn = fakeFetch(ok({ packet_id: 12, status: 'prefilled', prefilled_at: 'x', runs: 1 }));
    const r = await client(fn).postPrefilled(12, prefilledRequest as FillReport);
    const [url, init] = onlyCall(fn);
    expect(url).toBe(`${TRACKER_BASE}/packets/12/prefilled`);
    expect(init.method).toBe('POST');
    expect((init.headers as Record<string, string>)['Content-Type']).toBe('application/json');
    expect(JSON.parse(init.body as string)).toEqual(prefilledRequest);
    expect(r.ok).toBe(true);
  });

  it('postSubmitted sends the tab url, or an empty object', async () => {
    const fn = fakeFetch(ok(submitted200), ok(submittedAgain200));
    const c = client(fn);
    await c.postSubmitted(12, TAB_URL);
    await c.postSubmitted(12);
    expect(fn.mock.calls[0]![0]).toBe(`${TRACKER_BASE}/packets/12/submitted`);
    expect(JSON.parse(fn.mock.calls[0]![1].body as string)).toEqual({ url: TAB_URL });
    expect(JSON.parse(fn.mock.calls[1]![1].body as string)).toEqual({});
  });
});

describe('tracker client: kit-1.4 (approval, automation, claim)', () => {
  it('claim posts {} to /packets/12/claim with the bearer header and parses claim-200', async () => {
    const fn = fakeFetch(json(200, claim200));
    const r = await client(fn).claim(12);
    const [url, init] = onlyCall(fn);
    expect(url).toBe(`${TRACKER_BASE}/packets/12/claim`);
    expect(init.method).toBe('POST');
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer ' + TOKEN);
    expect(JSON.parse(init.body as string)).toEqual({});
    expect(r).toEqual({ ok: true, data: claim200.data });
  });

  it('claim maps the daily_cap 409', async () => {
    const r = await client(fakeFetch(json(409, claimCap409))).claim(12);
    expect(r).toMatchObject({ ok: false, code: 'daily_cap', status: 409 });
  });

  it('claim rejects a bad packet id without calling the tracker', async () => {
    const fn = fakeFetch();
    const r = await client(fn).claim(0);
    expect(r.ok).toBe(false);
    expect(fn).not.toHaveBeenCalled();
  });

  it('postSubmitted sends mode only when given', async () => {
    const fn = fakeFetch(ok(submitted200), ok(submitted200));
    const c = client(fn);
    await c.postSubmitted(12, TAB_URL, 'auto');
    await c.postSubmitted(12, TAB_URL);
    expect(JSON.parse(fn.mock.calls[0]![1].body as string)).toEqual({ url: TAB_URL, mode: 'auto' });
    expect(JSON.parse(fn.mock.calls[1]![1].body as string)).toEqual({ url: TAB_URL });
  });

  it('match-approved-200 parses with automation.eligible true', async () => {
    const r = await client(fakeFetch(ok(matchApproved200))).matchPacket(TAB_URL);
    expect(r.ok && r.data.automation.eligible).toBe(true);
    expect(r.ok && r.data.packet.status).toBe('approved');
    expect(r.ok && r.data.packet.approved_at).toBe('2026-11-29T21:30:00Z');
  });

  it('R17: packet.pressed_at is required and nullable', async () => {
    const r = await client(fakeFetch(ok(matchApproved200))).matchPacket(TAB_URL);
    expect(r.ok && r.data.packet.pressed_at).toBe('2026-11-29T20:45:00Z');
    expect(matchSchema.parse(match200).packet.pressed_at).toBeNull();
    const { pressed_at: _drop, ...packet } = match200.packet;
    expect(matchSchema.safeParse({ ...match200, packet }).success).toBe(false);
  });

  it('a match without automation fails the schema', () => {
    const { automation: _drop, ...rest } = match200;
    expect(matchSchema.safeParse(rest).success).toBe(false);
    expect(matchSchema.safeParse(match200).success).toBe(true);
  });

  it('the prefilled ack accepts approved and prefilled, nothing else', () => {
    const ack = { packet_id: 12, prefilled_at: '2026-11-29T22:00:00Z', runs: 1 };
    expect(prefilledAckSchema.safeParse({ ...ack, status: 'approved' }).success).toBe(true);
    expect(prefilledAckSchema.safeParse({ ...ack, status: 'prefilled' }).success).toBe(true);
    expect(prefilledAckSchema.safeParse({ ...ack, status: 'ready' }).success).toBe(false);
  });
});

describe('tracker client: responses', () => {
  it('maps 200 fixture', async () => {
    const r = await client(fakeFetch(ok(match200))).matchPacket(TAB_URL);
    expect(r).toEqual({ ok: true, data: match200 });
  });

  it('maps 409 ambiguous with candidates in data', async () => {
    const r = await client(fakeFetch(json(409, ambiguous409))).matchPacket(TAB_URL);
    expect(r.ok).toBe(false);
    if (r.ok) return;
    expect(r).toMatchObject({ kind: 'conflict', status: 409, code: 'ambiguous_match' });
    expect(r.message).toBe('2 packets match this page; pick one');
    expect(ambiguousCandidates(r)?.map((c) => c.packet_id)).toEqual([12, 15]);
  });

  it('maps a single-candidate 409 ambiguous the same way (contract v1.1)', async () => {
    const one = {
      ...ambiguous409,
      data: { candidates: [ambiguous409.data.candidates[0]] },
      error: { code: 'ambiguous_match', message: '1 packet matches through a query id; pick it' },
    };
    const r = await client(fakeFetch(json(409, one))).matchPacket(TAB_URL);
    expect(r.ok).toBe(false);
    if (r.ok) return;
    expect(r.kind).toBe('conflict');
    expect(ambiguousCandidates(r)?.map((c) => c.packet_id)).toEqual([12]);
  });

  it('ambiguousCandidates is null for other errors and malformed candidates', async () => {
    const r1 = await client(
      fakeFetch(fail(409, 'profile_not_approved', 'not approved')),
    ).matchPacket(TAB_URL);
    expect(r1.ok ? 'x' : ambiguousCandidates(r1)).toBeNull();
    const bad = { ...ambiguous409, data: { candidates: [] } };
    const r2 = await client(fakeFetch(json(409, bad))).matchPacket(TAB_URL);
    expect(r2.ok ? 'x' : ambiguousCandidates(r2)).toBeNull();
    const bad2 = { ...ambiguous409, data: { candidates: [{ packet_id: 'x' }] } };
    const r3 = await client(fakeFetch(json(409, bad2))).matchPacket(TAB_URL);
    expect(r3.ok ? 'x' : ambiguousCandidates(r3)).toBeNull();
  });

  it('maps 409 profile_not_approved code', async () => {
    const r = await client(
      fakeFetch(fail(409, 'profile_not_approved', 'profile.yaml is not approved')),
    ).getProfile();
    expect(r).toEqual({
      ok: false,
      kind: 'conflict',
      status: 409,
      code: 'profile_not_approved',
      message: 'profile.yaml is not approved',
    });
  });

  it('maps 401 to unauthorized', async () => {
    const r = await client(fakeFetch(fail(401, 'unauthorized', 'send the header'))).getProfile();
    expect(r).toMatchObject({ ok: false, kind: 'unauthorized', status: 401, code: 'unauthorized' });
  });

  it.each([
    [404, 'no_packet', 'not_found'],
    [400, 'validation', 'validation'],
    [413, 'too_large', 'validation'],
    [500, 'internal', 'server'],
    [503, 'down', 'server'],
  ] as const)('maps %i %s to %s', async (status, code, kind) => {
    const r = await client(fakeFetch(fail(status, code, 'm'))).matchPacket(TAB_URL);
    expect(r).toMatchObject({ ok: false, kind, status, code, message: 'm' });
  });

  it('maps a non-JSON body to server', async () => {
    const html = new Response('<html>proxy</html>', { status: 200 });
    const r = await client(fakeFetch(html)).getProfile();
    expect(r).toMatchObject({ ok: false, kind: 'server', status: 200 });
  });

  it('maps a 200 whose data does not match the contract to server', async () => {
    const r = await client(fakeFetch(ok({ packet: { id: 'x' } }))).matchPacket(TAB_URL);
    expect(r).toMatchObject({ ok: false, kind: 'server', code: 'invalid_response' });
  });

  it('drops EEO and unknown keys from the identity profile (defence in depth)', async () => {
    const tainted = {
      ...match200,
      profile: { ...match200.profile, gender: 'x', race: 'y', password: 'z' },
    };
    const r = await client(fakeFetch(ok(tainted))).matchPacket(TAB_URL);
    expect(r.ok).toBe(true);
    if (!r.ok) return;
    expect(Object.keys(r.data.profile)).not.toContain('gender');
    expect(Object.keys(r.data.profile)).not.toContain('race');
    expect(Object.keys(r.data.profile)).not.toContain('password');
  });

  it('maps rejected fetch to offline with OFFLINE_MESSAGE', async () => {
    const r = await client(fakeFetch(new TypeError('Failed to fetch'))).getProfile();
    expect(r).toEqual({
      ok: false,
      kind: 'offline',
      status: 0,
      code: 'offline',
      message: OFFLINE_MESSAGE,
    });
  });

  it('maps timeout to offline', async () => {
    const timeout = new DOMException('The operation timed out.', 'TimeoutError');
    const r = await client(fakeFetch(timeout)).matchPacket(TAB_URL);
    expect(r).toMatchObject({ ok: false, kind: 'offline', message: OFFLINE_MESSAGE });
  });

  it('uses an 8 second timeout signal', async () => {
    const spy = vi.spyOn(AbortSignal, 'timeout');
    await client(fakeFetch(ok(profileFixture))).getProfile();
    expect(spy).toHaveBeenCalledWith(8000);
  });

  it('getResume returns bytes, sha header and filename', async () => {
    const res = new Response(RESUME, {
      status: 200,
      headers: {
        'Content-Type': 'application/pdf',
        'Content-Disposition': 'attachment; filename="resume.pdf"',
        'X-Resume-SHA256': 'AB'.repeat(32),
      },
    });
    const fn = fakeFetch(res);
    const r = await client(fn).getResume(12);
    expect(onlyCall(fn)[0]).toBe(`${TRACKER_BASE}/packets/12/resume`);
    expect((onlyCall(fn)[1].headers as Record<string, string>).Accept).toBe('application/pdf');
    expect(r.ok).toBe(true);
    if (!r.ok) return;
    expect(Array.from(r.data.bytes)).toEqual(Array.from(RESUME));
    expect(r.data.sha256Header).toBe('ab'.repeat(32));
    expect(r.data.filename).toBe('resume.pdf');
  });

  it('getResume keeps only the base name of the file and refuses odd names', async () => {
    const mk = (disposition: string) =>
      new Response(RESUME, {
        status: 200,
        headers: {
          'Content-Type': 'application/pdf',
          'Content-Disposition': disposition,
          'X-Resume-SHA256': 'ab'.repeat(32),
        },
      });
    const r1 = await client(fakeFetch(mk('attachment; filename="../../etc/x.pdf"'))).getResume(1);
    expect(r1.ok && r1.data.filename).toBe('x.pdf');
    const r2 = await client(fakeFetch(mk('attachment'))).getResume(1);
    expect(r2).toMatchObject({ ok: false, kind: 'server', code: 'invalid_response' });
  });

  it('getResume maps the 409 sha mismatch envelope', async () => {
    const r = await client(
      fakeFetch(fail(409, 'resume_sha_mismatch', 'frozen resume changed on disk')),
    ).getResume(12);
    expect(r).toMatchObject({ ok: false, kind: 'conflict', code: 'resume_sha_mismatch' });
  });

  it('getResume refuses a missing sha header or a non-PDF body', async () => {
    const noSha = new Response(RESUME, {
      status: 200,
      headers: { 'Content-Type': 'application/pdf', 'Content-Disposition': 'filename="a.pdf"' },
    });
    expect(await client(fakeFetch(noSha)).getResume(12)).toMatchObject({
      ok: false,
      kind: 'server',
    });
    const html = new Response('<html>', {
      status: 200,
      headers: {
        'Content-Type': 'text/html',
        'Content-Disposition': 'filename="a.pdf"',
        'X-Resume-SHA256': 'ab'.repeat(32),
      },
    });
    expect(await client(fakeFetch(html)).getResume(12)).toMatchObject({
      ok: false,
      kind: 'server',
    });
  });

  it('postSubmitted returns already_submitted true on the second fixture', async () => {
    const c = client(fakeFetch(ok(submitted200), ok(submittedAgain200)));
    const first = await c.postSubmitted(12, TAB_URL);
    const again = await c.postSubmitted(12, TAB_URL);
    expect(first).toEqual({ ok: true, data: submitted200 });
    expect(again.ok && again.data.already_submitted).toBe(true);
  });

  it('every call targets TRACKER_BASE', () => {
    expect(allCalls.length).toBeGreaterThan(20);
    for (const [url] of allCalls) expect(url.startsWith(`${TRACKER_BASE}/`)).toBe(true);
  });
});
