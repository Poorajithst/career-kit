/**
 * The tracker executor (service worker): injection, frame vetting on the reported
 * origin, and FILL pinned to the vetted document.
 */
import { LOST_REPLY_MESSAGE, createTrackerExecutor } from '../execute';
import type { ExecInput } from '../fill';
import { DEFAULTS } from '@/lib/settings';

const TAB_ID = 7;
const URL_TOP = 'https://jobs.acme.com/apply/1';
const ACME = 'https://jobs.acme.com';

const INPUT: ExecInput = {
  fillMap: { firstName: 'Jordan' },
  answerBank: [],
  profileData: {
    workExperience: [],
    education: [],
    languages: [],
    linkedin: '',
    github: '',
    portfolio: '',
  },
  strict: true,
};

interface FakeFrame {
  frameId: number;
  parentFrameId?: number;
  url: string;
  documentId?: string;
  det?: Record<string, unknown>;
}

type Sent = { msg: { type: string } & Record<string, unknown>; opts: Record<string, unknown> };

function stubChrome(
  frames: FakeFrame[] | null,
  opts: { tabUrl?: string; fillReply?: unknown; fillThrows?: string; fillNoReply?: boolean } = {},
) {
  const sent: Sent[] = [];
  const docs = new Map((frames ?? []).map((f) => [f.frameId, f.documentId]));
  const chromeStub = {
    tabs: {
      get: vi.fn(async () => ({ id: TAB_ID, url: opts.tabUrl ?? URL_TOP })),
      sendMessage: vi.fn(
        async (_tab: number, msg: Sent['msg'], o: { frameId: number; documentId?: string }) => {
          if (o.documentId !== undefined && docs.get(o.frameId) !== o.documentId) {
            throw new Error('Receiving end does not exist.');
          }
          sent.push({ msg, opts: { ...o } });
          if (msg.type === 'DETECT_FORM') return frames?.find((f) => f.frameId === o.frameId)?.det;
          if (opts.fillThrows) throw new Error(opts.fillThrows);
          if (opts.fillNoReply) return undefined;
          return (
            opts.fillReply ?? {
              type: 'FILL_RESULT',
              result: {
                filled: 1,
                failed: 0,
                skipped: 0,
                total: 1,
                logs: [{ field: 'First Name' }],
              },
            }
          );
        },
      ),
    },
    scripting: { executeScript: vi.fn(async () => []) },
    webNavigation: {
      getAllFrames: vi.fn(async () => {
        if (!frames) throw new Error('no frames');
        return frames.map(({ det: _d, ...f }) => f);
      }),
    },
  };
  vi.stubGlobal('chrome', chromeStub);
  const navigate = (frameId: number, documentId: string) => docs.set(frameId, documentId);
  return { sent, chromeStub, navigate };
}

function executor() {
  const ensureOffscreen = vi.fn(async () => {});
  const exec = createTrackerExecutor({
    ensureOffscreen,
    loadSettings: async () => ({ ...DEFAULTS, mlDisabled: false }),
    settleMs: 0,
  });
  return { exec, ensureOffscreen };
}

afterEach(() => vi.unstubAllGlobals());

const top = (det: Record<string, unknown>): FakeFrame => ({
  frameId: 0,
  url: URL_TOP,
  documentId: 'D0',
  det: { isTop: true, origin: ACME, ...det },
});

describe('tracker executor', () => {
  it('sends FILL pinned to the vetted frame and document, strict, with no token', async () => {
    const { sent } = stubChrome([top({ hasForm: true })]);
    const { exec, ensureOffscreen } = executor();
    const res = await exec(INPUT, { id: TAB_ID, url: URL_TOP });
    expect(res.error).toBeNull();
    const fills = sent.filter((s) => s.msg.type === 'FILL');
    expect(fills).toHaveLength(1);
    expect(fills[0]!.opts).toEqual({ frameId: 0, documentId: 'D0' });
    expect(fills[0]!.msg).toMatchObject({
      type: 'FILL',
      fillMap: INPUT.fillMap,
      answerBank: [],
      profile: INPUT.profileData,
      strict: true,
    });
    expect(Object.keys(fills[0]!.msg).sort()).toEqual(
      ['answerBank', 'fillMap', 'profile', 'settings', 'strict', 'type'].sort(),
    );
    expect(sent.find((s) => s.msg.type === 'DETECT_FORM')!.opts).toEqual({
      frameId: 0,
      documentId: 'D0',
    });
    expect(ensureOffscreen).toHaveBeenCalled();
  });

  it('a delivered FILL returns the pinned frame for the auto-submit messages', async () => {
    stubChrome([top({ hasForm: true })]);
    const res = await executor().exec(INPUT, { id: TAB_ID, url: URL_TOP });
    expect(res.frame).toEqual({ frameId: 0, documentId: 'D0' });
  });

  it('a refused fill carries no frame', async () => {
    const { sent } = stubChrome([top({ hasForm: true })], { tabUrl: 'https://evil.example.test/' });
    const res = await executor().exec(INPUT, { id: TAB_ID, url: URL_TOP });
    expect(sent).toEqual([]);
    expect(res.frame).toBeUndefined();
  });

  it('about:blank whose real origin is third-party is never filled', async () => {
    const { sent } = stubChrome([
      top({ hasForm: false }),
      {
        frameId: 1,
        parentFrameId: 0,
        url: 'about:blank',
        documentId: 'D1',
        det: { hasForm: true, isTop: false, origin: 'https://evil.example' },
      },
    ]);
    const res = await executor().exec(INPUT, { id: TAB_ID, url: URL_TOP });
    expect(sent.some((s) => s.msg.type === 'FILL')).toBe(false);
    expect(res.error).toMatch(/third-party frame \(https:\/\/evil\.example\)/);
  });

  it('a frame that navigates after vetting does not receive FILL (documentId pin)', async () => {
    const frames: FakeFrame[] = [
      top({ hasForm: false }),
      {
        frameId: 2,
        parentFrameId: 0,
        url: `${ACME}/form`,
        documentId: 'D2',
        det: { hasForm: true, isTop: false, origin: ACME },
      },
    ];
    const { sent, chromeStub, navigate } = stubChrome(frames);
    const original = chromeStub.tabs.sendMessage.getMockImplementation()!;
    chromeStub.tabs.sendMessage.mockImplementation(async (tab, msg, o) => {
      const r = await original(tab, msg, o);
      if (msg.type === 'DETECT_FORM' && o.frameId === 2) navigate(2, 'D2-after');
      return r;
    });
    const res = await executor().exec(INPUT, { id: TAB_ID, url: URL_TOP });
    expect(sent.some((s) => s.msg.type === 'FILL')).toBe(false);
    expect(res.error).not.toBeNull();
  });

  it('refuses when the tab moved to another URL after the lookup', async () => {
    const { sent } = stubChrome([top({ hasForm: true })], { tabUrl: 'https://evil.example/' });
    const res = await executor().exec(INPUT, { id: TAB_ID, url: URL_TOP });
    expect(res.error).toBe('The page changed before the fill started; nothing was filled.');
    expect(sent).toEqual([]);
  });

  it('fails closed when the frame list is unavailable', async () => {
    const { sent } = stubChrome(null);
    const res = await executor().exec(INPUT, { id: TAB_ID, url: URL_TOP });
    expect(res.error).toMatch(/nothing was filled/);
    expect(sent.some((s) => s.msg.type === 'FILL')).toBe(false);
  });

  it('fails closed when the chosen frame has no documentId', async () => {
    const { sent } = stubChrome([
      { frameId: 0, url: URL_TOP, det: { hasForm: true, isTop: true } },
    ]);
    const res = await executor().exec(INPUT, { id: TAB_ID, url: URL_TOP });
    expect(res.error).toMatch(/nothing was filled/);
    expect(sent.some((s) => s.msg.type === 'FILL')).toBe(false);
  });

  it('a content-script error reply is an error, not a fill', async () => {
    stubChrome([top({ hasForm: true })], {
      fillReply: {
        type: 'FILL_RESULT',
        result: { filled: 0, total: 0 },
        error: 'fillMap too large',
      },
    });
    const res = await executor().exec(INPUT, { id: TAB_ID, url: URL_TOP });
    expect(res.error).toBe('fillMap too large');
  });

  it('restricted pages are refused before injection', async () => {
    const { chromeStub } = stubChrome([top({ hasForm: true })], { tabUrl: 'chrome://settings' });
    const res = await executor().exec(INPUT, { id: TAB_ID, url: 'chrome://settings' });
    expect(res.error).not.toBeNull();
    expect(chromeStub.scripting.executeScript).not.toHaveBeenCalled();
  });

  it('a packet binding refuses an ATS iframe of another ATS', async () => {
    const { sent } = stubChrome([
      top({ hasForm: false }),
      {
        frameId: 4,
        parentFrameId: 0,
        url: 'https://jobs.lever.co/evil/1/apply',
        documentId: 'D4',
        det: { hasForm: true, isTop: false, origin: 'https://jobs.lever.co' },
      },
    ]);
    const binding = {
      applyUrl: 'https://job-boards.greenhouse.io/acme/jobs/1',
      ats: 'greenhouse' as const,
    };
    const res = await executor().exec(INPUT, { id: TAB_ID, url: URL_TOP, binding });
    expect(sent.some((s) => s.msg.type === 'FILL')).toBe(false);
    expect(res.error).toMatch(/third-party frame \(https:\/\/jobs\.lever\.co\)/);
  });

  it("a packet binding allows the packet's own ATS iframe", async () => {
    const { sent } = stubChrome([
      top({ hasForm: false }),
      {
        frameId: 4,
        parentFrameId: 0,
        url: 'https://job-boards.greenhouse.io/embed/job_app?for=acme&token=1',
        documentId: 'D4',
        det: { hasForm: true, isTop: false, origin: 'https://job-boards.greenhouse.io' },
      },
    ]);
    const binding = {
      applyUrl: 'https://job-boards.greenhouse.io/acme/jobs/1',
      ats: 'greenhouse' as const,
    };
    const res = await executor().exec(INPUT, { id: TAB_ID, url: URL_TOP, binding });
    expect(res.error).toBeNull();
    expect(sent.find((s) => s.msg.type === 'FILL')!.opts).toEqual({ frameId: 4, documentId: 'D4' });
  });
});

/** "Nothing reached the page" vs "FILL was sent but no reply came back". */
describe('tracker executor: lost FILL replies', () => {
  it.each([
    [
      'the page navigated during the fill (iCIMS)',
      { fillThrows: 'The message port closed before a response was received.' },
    ],
    ['the content script sent no reply', { fillNoReply: true }],
    [
      'the content script failed mid-fill',
      {
        fillReply: {
          type: 'FILL_RESULT',
          result: { filled: 0, total: 0 },
          error: 'Cannot read properties of null',
        },
      },
    ],
  ])('%s: lostReply, never "Nothing was filled"', async (_name, opts) => {
    const { sent } = stubChrome([top({ hasForm: true })], opts);
    const res = await executor().exec(INPUT, { id: TAB_ID, url: URL_TOP });
    expect(sent.filter((s) => s.msg.type === 'FILL')).toHaveLength(1);
    expect(res.lostReply).toBe(true);
    expect(res.error).toBe(LOST_REPLY_MESSAGE);
    expect(res.result.failure?.title).not.toBe('Nothing was filled');
    expect(res.result.failure?.message).toBe(LOST_REPLY_MESSAGE);
  });

  it.each([
    [
      'FILL never delivered (receiving end gone)',
      { fillThrows: 'Could not establish connection. Receiving end does not exist.' },
    ],
    [
      'the content script refused the payload',
      {
        fillReply: {
          type: 'FILL_RESULT',
          result: { filled: 0, total: 0 },
          error: 'fillMap too large',
        },
      },
    ],
  ])('%s: nothing reached the page', async (_name, opts) => {
    stubChrome([top({ hasForm: true })], opts);
    const res = await executor().exec(INPUT, { id: TAB_ID, url: URL_TOP });
    expect(res.lostReply).toBeFalsy();
    expect(res.result.failure?.title).toBe('Nothing was filled');
    expect(res.frame).toBeUndefined();
  });

  it('failures before FILL are "Nothing was filled" and not lost replies', async () => {
    stubChrome([top({ hasForm: true })], { tabUrl: 'https://evil.example/' });
    const res = await executor().exec(INPUT, { id: TAB_ID, url: URL_TOP });
    expect(res.lostReply).toBeFalsy();
    expect(res.result.failure?.title).toBe('Nothing was filled');
  });
});
