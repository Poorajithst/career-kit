import { createHash } from 'node:crypto';
import type { TrackerClient } from '../client';
import { OFFLINE_MESSAGE } from '../client';
import type { ExecInput, ExecResult } from '../fill';
import { LOST_REPLY_MESSAGE } from '../execute';
import { TRACKER_PORT, createTrackerService, type TrackerServiceDeps } from '../service';
import { TRACKER_TABS_KEY, sessionTabStore } from '../tab-state';
import type { PacketMatch, TrackerError, TrackerResult } from '../types';
import match200 from './fixtures/match-200.json';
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
  ])('$type from a content script is refused and does nothing', async (message) => {
    const t = setup();
    expect(await t.send(message, CONTENT)).toEqual({ ok: false, error: 'forbidden' });
    expect(t.deps.saveToken).not.toHaveBeenCalled();
    expect(t.deps.clearToken).not.toHaveBeenCalled();
    expect(t.deps.loadToken).not.toHaveBeenCalled();
    expect(t.deps.runFill).not.toHaveBeenCalled();
    expect(t.client.postSubmitted).not.toHaveBeenCalled();
  });

  it.each([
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
    expect(t.client.postSubmitted).toHaveBeenCalledWith(12, TAB_URL);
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
    expect(res.error).toMatch(/Pick one/);
    expect(t.deps.execute).toHaveBeenCalledTimes(1);
  });
});
