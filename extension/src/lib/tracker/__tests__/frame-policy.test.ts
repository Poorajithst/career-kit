import {
  countFormFields,
  blockedFrameLogs,
  frameIdentity,
  frameSendOptions,
  isAtsUrl,
  partitionFrames,
  pickFillFrame,
  thirdPartyFrameWarning,
  type FrameDetection,
  type FrameInfo,
} from '../frame-policy';

const TOP = 'https://jobs.acme.com/apply/123';

type Page = Record<number, FrameDetection>;

/** Mirrors background.ts executeFill: DETECT_FORM via pickFillFrame, then FILL to the chosen frame. */
async function runFill(frames: FrameInfo[], page: Page) {
  const sent: Array<{ type: string; frameId: number }> = [];
  const send = async (type: string, frameId: number) => {
    sent.push({ type, frameId });
    return type === 'DETECT_FORM' ? page[frameId] : undefined;
  };
  const choice = await pickFillFrame(frames, (frameId) => send('DETECT_FORM', frameId));
  if (choice.frameId !== null) await send('FILL', choice.frameId);
  return { choice, sent };
}

const ACME = 'https://jobs.acme.com';

describe('frame policy', () => {
  it('a cross-origin non-ATS iframe is never sent DETECT_FORM or FILL', async () => {
    const frames = [
      { frameId: 0, url: TOP },
      { frameId: 7, parentFrameId: 0, url: 'https://chat.widget.example/embed' },
    ];
    const { choice, sent } = await runFill(frames, {
      0: { hasForm: false, isTop: true },
      7: { hasForm: true, isTop: false },
    });
    expect(sent.filter((m) => m.frameId === 7)).toEqual([]);
    expect(choice).toEqual({ frameId: null, blockedOrigins: ['https://chat.widget.example'] });
  });

  it('the same-origin form is chosen over a third-party iframe form', async () => {
    const frames = [
      { frameId: 0, url: TOP },
      { frameId: 4, parentFrameId: 0, url: 'https://ads.tracker.example/frame' },
    ];
    const { choice, sent } = await runFill(frames, {
      0: { hasForm: true, isTop: true },
      4: { hasForm: true, isTop: false },
    });
    expect(choice.frameId).toBe(0);
    expect(sent).toEqual([
      { type: 'DETECT_FORM', frameId: 0 },
      { type: 'FILL', frameId: 0 },
    ]);
  });

  it('a same-origin iframe form is still preferred, as upstream does', async () => {
    const frames = [
      { frameId: 0, url: TOP },
      { frameId: 2, parentFrameId: 0, url: 'https://jobs.acme.com/embedded-form' },
    ];
    const { choice } = await runFill(frames, {
      0: { hasForm: true, isTop: true },
      2: { hasForm: true, isTop: false, origin: ACME },
    });
    expect(choice.frameId).toBe(2);
  });

  it('an ATS iframe embedded on the employer site is filled', async () => {
    const frames = [
      { frameId: 0, url: 'https://www.acme.com/careers/role' },
      {
        frameId: 3,
        parentFrameId: 0,
        url: 'https://job-boards.greenhouse.io/embed/job_app?for=acme',
      },
      { frameId: 5, parentFrameId: 0, url: 'https://newsletter.example/signup' },
    ];
    const { choice, sent } = await runFill(frames, {
      0: { hasForm: false, isTop: true },
      3: { hasForm: true, isTop: false, origin: 'https://job-boards.greenhouse.io' },
      5: { hasForm: true, isTop: false, origin: 'https://newsletter.example' },
    });
    expect(choice.frameId).toBe(3);
    expect(sent.some((m) => m.frameId === 5)).toBe(false);
  });

  it('about:blank frames inherit the parent origin', () => {
    const { allowed, blockedOrigins } = partitionFrames([
      { frameId: 0, url: TOP },
      { frameId: 1, parentFrameId: 0, url: 'about:blank' },
      { frameId: 2, parentFrameId: 0, url: 'https://evil.example/x' },
      { frameId: 3, parentFrameId: 2, url: 'about:srcdoc' },
      { frameId: 4, parentFrameId: 0, url: 'data:text/html,<form>' },
    ]);
    expect(allowed.map((f) => f.frameId)).toEqual([0, 1]);
    expect(blockedOrigins).toEqual(['https://evil.example', 'data:']);
  });

  it('falls back to the top frame when the frame list is unavailable', async () => {
    const { choice } = await runFill([{ frameId: 0 }], { 0: { hasForm: true, isTop: true } });
    expect(choice).toEqual({ frameId: 0, blockedOrigins: [] });
  });

  it('a frame whose content script does not answer is skipped', async () => {
    const choice = await pickFillFrame(
      [
        { frameId: 0, url: TOP },
        { frameId: 1, parentFrameId: 0, url: TOP },
      ],
      async (id) => {
        if (id === 1) throw new Error('no receiver');
        return { hasForm: true, isTop: true };
      },
    );
    expect(choice.frameId).toBe(0);
  });

  it.each([
    ['https://boards.greenhouse.io/acme/jobs/1', true],
    ['https://jobs.lever.co/acme/1/apply', true],
    ['https://jobs.ashbyhq.com/acme/1', true],
    ['https://acme.wd5.myworkdayjobs.com/en-US/x', true],
    ['https://wd3.myworkday.com/acme/d/inst', true],
    ['https://careers-acme.icims.com/jobs/1', true],
    ['https://acme.eightfold.ai/careers', true],
    ['https://www.amazon.jobs/en/jobs/1', true],
    ['https://jobs.careers.microsoft.com/global/en/job/1', true],
    ['https://www.google.com/about/careers/applications/apply/1', true],
    ['https://www.google.com/search?q=careers', false],
    ['http://boards.greenhouse.io/acme', false],
    ['https://evilgreenhouse.io/x', false],
    ['https://greenhouse.io.evil.example/x', false],
    ['https://microsoft.com/careers', false],
  ])('isAtsUrl(%s) is %s', (url, expected) => {
    expect(isAtsUrl(new URL(url))).toBe(expected);
  });
});

/**
 * An about:blank frame's origin is its navigation initiator's, not its parent's.
 * The content script reports `self.origin`; non-top frames are vetted on that, and
 * DETECT_FORM / FILL are pinned to the vetted documentId.
 */
describe('frame policy: reported origin and documentId', () => {
  type Sent = { type: string; frameId: number; documentId?: string };

  /** A tab whose frames hold documents; a message pinned to a stale documentId is not delivered. */
  function fakeTab(frames: Array<FrameInfo & { det: FrameDetection }>) {
    const sent: Sent[] = [];
    const current = new Map(frames.map((f) => [f.frameId, f.documentId]));
    const send = async (type: string, opts: { frameId: number; documentId?: string }) => {
      if (opts.documentId !== undefined && current.get(opts.frameId) !== opts.documentId) {
        throw new Error('Could not establish connection. Receiving end does not exist.');
      }
      sent.push({ type, ...opts });
      return frames.find((f) => f.frameId === opts.frameId)?.det;
    };
    const navigate = (frameId: number, documentId: string) => current.set(frameId, documentId);
    return { sent, send, navigate };
  }

  async function fill(tab: ReturnType<typeof fakeTab>, frames: FrameInfo[]) {
    const choice = await pickFillFrame(frames, (frameId, documentId) =>
      tab.send('DETECT_FORM', frameSendOptions(frameId, documentId)),
    );
    let delivered = false;
    if (choice.frameId !== null) {
      await tab
        .send('FILL', frameSendOptions(choice.frameId, choice.documentId))
        .then(() => (delivered = true))
        .catch(() => (delivered = false));
    }
    return { choice, delivered };
  }

  it('about:blank under the top frame that reports a third-party origin is never filled', async () => {
    const frames = [
      {
        frameId: 0,
        url: TOP,
        documentId: 'D0',
        det: { hasForm: false, isTop: true, origin: ACME },
      },
      {
        frameId: 1,
        parentFrameId: 0,
        url: 'about:blank',
        documentId: 'D1',
        det: { hasForm: true, isTop: false, origin: 'https://evil.example' },
      },
    ];
    const tab = fakeTab(frames);
    const { choice, delivered } = await fill(tab, frames);
    expect(choice.frameId).toBeNull();
    expect(choice.blockedOrigins).toEqual(['https://evil.example']);
    expect(tab.sent.filter((m) => m.type === 'FILL')).toEqual([]);
    expect(delivered).toBe(false);
  });

  it('about:blank reporting the top origin is filled, pinned to its documentId', async () => {
    const frames = [
      {
        frameId: 0,
        url: TOP,
        documentId: 'D0',
        det: { hasForm: false, isTop: true, origin: ACME },
      },
      {
        frameId: 1,
        parentFrameId: 0,
        url: 'about:blank',
        documentId: 'D1',
        det: { hasForm: true, isTop: false, origin: ACME },
      },
    ];
    const tab = fakeTab(frames);
    const { choice, delivered } = await fill(tab, frames);
    expect(choice).toEqual({ frameId: 1, documentId: 'D1', blockedOrigins: [] });
    expect(delivered).toBe(true);
    expect(tab.sent).toContainEqual({ type: 'FILL', frameId: 1, documentId: 'D1' });
    expect(tab.sent).toContainEqual({ type: 'DETECT_FORM', frameId: 1, documentId: 'D1' });
  });

  it('a srcdoc frame whose real origin is opaque ("null") is never filled', async () => {
    const frames = [
      {
        frameId: 0,
        url: TOP,
        documentId: 'D0',
        det: { hasForm: false, isTop: true, origin: ACME },
      },
      {
        frameId: 2,
        parentFrameId: 0,
        url: 'about:srcdoc',
        documentId: 'D2',
        det: { hasForm: true, isTop: false, origin: 'null' },
      },
    ];
    const tab = fakeTab(frames);
    const { choice } = await fill(tab, frames);
    expect(choice.frameId).toBeNull();
    expect(tab.sent.some((m) => m.type === 'FILL')).toBe(false);
  });

  it('a srcdoc frame reporting a third-party origin is never filled', async () => {
    const frames = [
      { frameId: 0, url: TOP, documentId: 'D0', det: { hasForm: true, isTop: true, origin: ACME } },
      {
        frameId: 2,
        parentFrameId: 0,
        url: 'about:srcdoc',
        documentId: 'D2',
        det: { hasForm: true, isTop: false, origin: 'https://ads.example' },
      },
    ];
    const tab = fakeTab(frames);
    const { choice } = await fill(tab, frames);
    expect(choice).toEqual({
      frameId: 0,
      documentId: 'D0',
      blockedOrigins: ['https://ads.example'],
    });
  });

  it('a non-top frame that reports no origin is never filled (fail closed)', async () => {
    const frames = [
      {
        frameId: 0,
        url: TOP,
        documentId: 'D0',
        det: { hasForm: false, isTop: true, origin: ACME },
      },
      {
        frameId: 3,
        parentFrameId: 0,
        url: `${ACME}/embedded`,
        documentId: 'D3',
        det: { hasForm: true, isTop: false },
      },
    ];
    const tab = fakeTab(frames);
    const { choice } = await fill(tab, frames);
    expect(choice.frameId).toBeNull();
  });

  it('a frame URL on an ATS host whose reported origin is elsewhere is never filled', async () => {
    const frames = [
      {
        frameId: 0,
        url: 'https://www.acme.com/careers',
        documentId: 'D0',
        det: { hasForm: false, isTop: true, origin: 'https://www.acme.com' },
      },
      {
        frameId: 4,
        parentFrameId: 0,
        url: 'https://job-boards.greenhouse.io/embed/job_app?for=acme',
        documentId: 'D4',
        det: { hasForm: true, isTop: false, origin: 'https://evil.example' },
      },
    ];
    const tab = fakeTab(frames);
    expect((await fill(tab, frames)).choice.frameId).toBeNull();
  });

  it('an ATS frame reporting its ATS origin is filled', async () => {
    const frames = [
      {
        frameId: 0,
        url: 'https://www.acme.com/careers',
        documentId: 'D0',
        det: { hasForm: false, isTop: true, origin: 'https://www.acme.com' },
      },
      {
        frameId: 4,
        parentFrameId: 0,
        url: 'https://job-boards.greenhouse.io/embed/job_app?for=acme',
        documentId: 'D4',
        det: { hasForm: true, isTop: false, origin: 'https://job-boards.greenhouse.io' },
      },
    ];
    const tab = fakeTab(frames);
    expect((await fill(tab, frames)).choice).toEqual({
      frameId: 4,
      documentId: 'D4',
      blockedOrigins: [],
    });
  });

  it('a frame that navigated after it was vetted does not receive FILL', async () => {
    const frames = [
      {
        frameId: 0,
        url: TOP,
        documentId: 'D0',
        det: { hasForm: false, isTop: true, origin: ACME },
      },
      {
        frameId: 1,
        parentFrameId: 0,
        url: `${ACME}/form`,
        documentId: 'D1',
        det: { hasForm: true, isTop: false, origin: ACME },
      },
    ];
    const tab = fakeTab(frames);
    const choice = await pickFillFrame(frames, (frameId, documentId) =>
      tab.send('DETECT_FORM', frameSendOptions(frameId, documentId)),
    );
    expect(choice.documentId).toBe('D1');
    tab.navigate(1, 'D1-evil');
    await expect(
      tab.send('FILL', frameSendOptions(choice.frameId!, choice.documentId)),
    ).rejects.toThrow();
    expect(tab.sent.some((m) => m.type === 'FILL')).toBe(false);
  });

  it('the content script reports its own origin and URL (frameIdentity)', () => {
    const fake = { origin: 'https://evil.example', location: { href: 'about:blank' } };
    expect(frameIdentity(fake)).toEqual({ origin: 'https://evil.example', href: 'about:blank' });
  });

  it('content.ts DETECT_FORM replies with frameIdentity()', async () => {
    const { readFileSync } = await import('node:fs');
    const src = readFileSync('src/entrypoints/content.ts', 'utf8');
    expect(src).toMatch(
      /sendResponse\(\{\s*hasForm,\s*isTop: window === window\.top,\s*formElements,\s*\.\.\.frameIdentity\(\)/,
    );
  });

  it('frameSendOptions pins the documentId when it is known', () => {
    expect(frameSendOptions(3, 'DOC')).toEqual({ frameId: 3, documentId: 'DOC' });
    expect(frameSendOptions(0, undefined)).toEqual({ frameId: 0 });
  });

  it('long or data: blocked origins are shortened for display', async () => {
    const long = `https://${'a'.repeat(300)}.example`;
    const frames = [
      {
        frameId: 0,
        url: TOP,
        documentId: 'D0',
        det: { hasForm: false, isTop: true, origin: ACME },
      },
      {
        frameId: 1,
        parentFrameId: 0,
        url: 'about:blank',
        documentId: 'D1',
        det: { hasForm: true, isTop: false, origin: long },
      },
      {
        frameId: 2,
        parentFrameId: 0,
        url: 'data:text/html,<form>secret</form>',
        documentId: 'D2',
        det: { hasForm: true },
      },
    ];
    const tab = fakeTab(frames);
    const { choice } = await fill(tab, frames);
    for (const o of choice.blockedOrigins) expect(o.length).toBeLessThanOrEqual(200);
    expect(choice.blockedOrigins).toContain('data:');
  });
});

/**
 * A frame is allowed only when every frame above it is allowed; on the tracker
 * path a cross-origin frame must belong to the packet (its apply_url origin or its
 * ATS's hosts); a real top/same-origin form beats any cross-origin iframe.
 */
describe('frame policy: ancestors, packet binding and preference', () => {
  const EMPLOYER = 'https://jobs.employer.com';
  const GH_BINDING = {
    applyUrl: 'https://job-boards.greenhouse.io/example-research/jobs/1234500001',
    ats: 'greenhouse' as const,
  };

  async function choose(
    frames: Array<FrameInfo & { det?: FrameDetection }>,
    binding?: { applyUrl: string; ats: 'greenhouse' | 'lever' | 'workday' | 'other' },
  ) {
    const detected: number[] = [];
    const choice = await pickFillFrame(
      frames,
      async (frameId) => {
        detected.push(frameId);
        return frames.find((f) => f.frameId === frameId)?.det;
      },
      binding,
    );
    return { choice, detected };
  }

  it('probe: an ATS page inside an ad iframe is refused', async () => {
    const frames = [
      {
        frameId: 0,
        url: `${EMPLOYER}/apply`,
        det: { hasForm: true, isTop: true, origin: EMPLOYER, formElements: 9 },
      },
      { frameId: 1, parentFrameId: 0, url: 'https://ads.evil.example/slot' },
      {
        frameId: 2,
        parentFrameId: 1,
        url: 'https://boards.greenhouse.io/evilcorp/jobs/1',
        det: {
          hasForm: true,
          isTop: false,
          origin: 'https://boards.greenhouse.io',
          formElements: 20,
        },
      },
    ];
    for (const binding of [undefined, GH_BINDING]) {
      const { choice, detected } = await choose(frames, binding);
      expect(choice.frameId).toBe(0);
      expect(detected).not.toContain(2);
      expect(choice.blockedOrigins).toEqual(
        expect.arrayContaining(['https://ads.evil.example', 'https://boards.greenhouse.io']),
      );
    }
  });

  it('the nested ATS frame is refused even when the employer top has no form', async () => {
    const { choice } = await choose(
      [
        {
          frameId: 0,
          url: `${EMPLOYER}/apply`,
          det: { hasForm: false, isTop: true, origin: EMPLOYER },
        },
        { frameId: 1, parentFrameId: 0, url: 'https://ads.evil.example/slot' },
        {
          frameId: 2,
          parentFrameId: 1,
          url: 'https://boards.greenhouse.io/evilcorp/jobs/1',
          det: { hasForm: true, isTop: false, origin: 'https://boards.greenhouse.io' },
        },
      ],
      GH_BINDING,
    );
    expect(choice.frameId).toBeNull();
  });

  it('a frame under an about:blank whose real origin is third-party is refused', async () => {
    const { choice } = await choose([
      {
        frameId: 0,
        url: `${EMPLOYER}/apply`,
        det: { hasForm: false, isTop: true, origin: EMPLOYER },
      },
      {
        frameId: 1,
        parentFrameId: 0,
        url: 'about:blank',
        det: { hasForm: false, isTop: false, origin: 'https://ads.evil.example' },
      },
      {
        frameId: 2,
        parentFrameId: 1,
        url: 'https://boards.greenhouse.io/evilcorp/jobs/1',
        det: { hasForm: true, isTop: false, origin: 'https://boards.greenhouse.io' },
      },
    ]);
    expect(choice.frameId).toBeNull();
    expect(choice.blockedOrigins).toContain('https://ads.evil.example');
  });

  it('a frame whose parent is not in the frame list is refused', async () => {
    const { choice } = await choose([
      {
        frameId: 0,
        url: `${EMPLOYER}/apply`,
        det: { hasForm: false, isTop: true, origin: EMPLOYER },
      },
      {
        frameId: 2,
        parentFrameId: 7,
        url: 'https://boards.greenhouse.io/x/jobs/1',
        det: { hasForm: true, isTop: false, origin: 'https://boards.greenhouse.io' },
      },
    ]);
    expect(choice.frameId).toBeNull();
  });

  it('a legitimate Greenhouse embed on the employer page is filled (packet on greenhouse)', async () => {
    const { choice } = await choose(
      [
        {
          frameId: 0,
          url: 'https://www.example.test/careers/jobs?gh_jid=1234500001',
          det: { hasForm: false, isTop: true, origin: 'https://www.example.test' },
        },
        {
          frameId: 3,
          parentFrameId: 0,
          url: 'https://job-boards.greenhouse.io/embed/job_app?for=example-research&token=1234500001',
          det: {
            hasForm: true,
            isTop: false,
            origin: 'https://job-boards.greenhouse.io',
            formElements: 14,
          },
        },
      ],
      GH_BINDING,
    );
    expect(choice.frameId).toBe(3);
  });

  it('the embed still wins over a weak top form (a search box)', async () => {
    const { choice } = await choose(
      [
        {
          frameId: 0,
          url: 'https://www.example.test/careers/jobs?gh_jid=1234500001',
          det: { hasForm: true, isTop: true, origin: 'https://www.example.test', formElements: 2 },
        },
        {
          frameId: 3,
          parentFrameId: 0,
          url: 'https://job-boards.greenhouse.io/embed/job_app?for=example-research&token=1234500001',
          det: {
            hasForm: true,
            isTop: false,
            origin: 'https://job-boards.greenhouse.io',
            formElements: 14,
          },
        },
      ],
      GH_BINDING,
    );
    expect(choice.frameId).toBe(3);
  });

  it('a community.workday.com frame no longer beats the employer form', async () => {
    expect(isAtsUrl(new URL('https://community.workday.com/x'))).toBe(false);
    const { choice } = await choose([
      {
        frameId: 0,
        url: `${EMPLOYER}/apply`,
        det: { hasForm: true, isTop: true, origin: EMPLOYER, formElements: 9 },
      },
      {
        frameId: 1,
        parentFrameId: 0,
        url: 'https://community.workday.com/x',
        det: { hasForm: true, isTop: false, origin: 'https://community.workday.com' },
      },
    ]);
    expect(choice.frameId).toBe(0);
    expect(choice.blockedOrigins).toContain('https://community.workday.com');
  });

  it("an ATS frame of another ATS than the packet's is refused", async () => {
    const { choice, detected } = await choose(
      [
        {
          frameId: 0,
          url: `${EMPLOYER}/apply`,
          det: { hasForm: false, isTop: true, origin: EMPLOYER },
        },
        {
          frameId: 4,
          parentFrameId: 0,
          url: 'https://jobs.lever.co/evilcorp/1/apply',
          det: { hasForm: true, isTop: false, origin: 'https://jobs.lever.co' },
        },
      ],
      GH_BINDING,
    );
    expect(choice.frameId).toBeNull();
    expect(detected).not.toContain(4);
  });

  it("a frame on the packet's apply_url origin is allowed; ats 'other' allows nothing else", async () => {
    const frames = [
      {
        frameId: 0,
        url: `${EMPLOYER}/careers`,
        det: { hasForm: false, isTop: true, origin: EMPLOYER },
      },
      {
        frameId: 5,
        parentFrameId: 0,
        url: 'https://apply.partner.example/form/9',
        det: { hasForm: true, isTop: false, origin: 'https://apply.partner.example' },
      },
      {
        frameId: 6,
        parentFrameId: 0,
        url: 'https://boards.greenhouse.io/x/jobs/1',
        det: { hasForm: true, isTop: false, origin: 'https://boards.greenhouse.io' },
      },
    ];
    const { choice } = await choose(frames, {
      applyUrl: 'https://apply.partner.example/form/9',
      ats: 'other',
    });
    expect(choice.frameId).toBe(5);
    expect(choice.blockedOrigins).toContain('https://boards.greenhouse.io');
  });

  it('a Workday packet allows myworkdayjobs frames only', async () => {
    const binding = {
      applyUrl: 'https://acme.wd1.myworkdayjobs.com/en-US/x/job/a_1',
      ats: 'workday' as const,
    };
    const frames = [
      {
        frameId: 0,
        url: `${EMPLOYER}/careers`,
        det: { hasForm: false, isTop: true, origin: EMPLOYER },
      },
      {
        frameId: 5,
        parentFrameId: 0,
        url: 'https://other.wd5.myworkdayjobs.com/x',
        det: { hasForm: true, isTop: false, origin: 'https://other.wd5.myworkdayjobs.com' },
      },
    ];
    expect((await choose(frames, binding)).choice.frameId).toBe(5);
    expect((await choose(frames, { ...binding, ats: 'lever' })).choice.frameId).toBeNull();
  });
});

/**
 * With a packet bound, the packet's frame (its ATS hosts, or its apply_url
 * origin when that is not the top) comes before any top form, unless the packet's
 * apply_url is the top page itself. With no packet (a non-tracker PURA fill), upstream's
 * order is kept exactly: the first non-top frame with a form wins, else the top frame.
 */
describe('frame policy: frame choice order', () => {
  const EMPLOYER = 'https://www.example.test';
  const GH_JID_PAGE = `${EMPLOYER}/careers/jobs?gh_jid=1234500001`;
  const EMBED = {
    frameId: 3,
    parentFrameId: 0,
    url: 'https://job-boards.greenhouse.io/embed/job_app?for=example-research&token=1234500001',
    det: {
      hasForm: true,
      isTop: false,
      origin: 'https://job-boards.greenhouse.io',
      formElements: 14,
    },
  };
  const top = (url: string, formElements: number) => ({
    frameId: 0,
    url,
    det: { hasForm: true, isTop: true, origin: new URL(url).origin, formElements },
  });

  async function choose(
    frames: Array<FrameInfo & { det?: FrameDetection }>,
    binding?: { applyUrl: string; ats: 'greenhouse' | 'other' },
  ) {
    return pickFillFrame(frames, async (id) => frames.find((f) => f.frameId === id)?.det, binding);
  }

  it.each([3, 4, 5])(
    'packet bound: a %i-field newsletter/login form on top loses to the Greenhouse embed',
    async (fields) => {
      const binding = {
        applyUrl: 'https://job-boards.greenhouse.io/example-research/jobs/1234500001',
        ats: 'greenhouse' as const,
      };
      expect((await choose([top(GH_JID_PAGE, fields), EMBED], binding)).frameId).toBe(3);
    },
  );

  it('packet bound, gh_jid apply_url on the top origin: the embed still wins', async () => {
    const binding = { applyUrl: GH_JID_PAGE, ats: 'greenhouse' as const };
    expect((await choose([top(GH_JID_PAGE, 5), EMBED], binding)).frameId).toBe(3);
  });

  it('packet bound, apply_url is the top page: the top form wins', async () => {
    const binding = { applyUrl: `${EMPLOYER}/apply/123`, ats: 'greenhouse' as const };
    expect((await choose([top(`${EMPLOYER}/apply/123`, 5), EMBED], binding)).frameId).toBe(0);
    const other = { applyUrl: `${EMPLOYER}/apply/123`, ats: 'other' as const };
    expect((await choose([top(`${EMPLOYER}/apply/123`, 2)], other)).frameId).toBe(0);
  });

  it('packet bound, the top page is on the packet ATS host: the top form wins', async () => {
    const url = 'https://job-boards.greenhouse.io/example-research/jobs/1234500001';
    const binding = { applyUrl: url, ats: 'greenhouse' as const };
    expect((await choose([top(url, 14)], binding)).frameId).toBe(0);
  });

  it('packet bound, no packet frame has a form: falls back to upstream order', async () => {
    const binding = {
      applyUrl: 'https://job-boards.greenhouse.io/example-research/jobs/1234500001',
      ats: 'greenhouse' as const,
    };
    const noForm = { ...EMBED, det: { ...EMBED.det, hasForm: false } };
    expect((await choose([top(GH_JID_PAGE, 5), noForm], binding)).frameId).toBe(0);
  });

  it('no packet: the same page uses upstream order (first non-top frame with a form)', async () => {
    expect((await choose([top(GH_JID_PAGE, 9), EMBED])).frameId).toBe(3);
    expect((await choose([top(GH_JID_PAGE, 2), EMBED])).frameId).toBe(3);
  });

  it('no packet: upstream order exactly, frame list order decides among non-top frames', async () => {
    const same = (id: number) => ({
      frameId: id,
      parentFrameId: 0,
      url: `${EMPLOYER}/f${id}`,
      det: { hasForm: true, isTop: false, origin: EMPLOYER, formElements: 1 },
    });
    expect((await choose([top(GH_JID_PAGE, 30), same(7), EMBED])).frameId).toBe(7);
    expect((await choose([top(GH_JID_PAGE, 30), EMBED, same(7)])).frameId).toBe(3);
    expect((await choose([EMBED, top(GH_JID_PAGE, 30)])).frameId).toBe(3);
    expect((await choose([top(GH_JID_PAGE, 30)])).frameId).toBe(0);
  });
});

describe('form field selector', () => {
  it('hidden inputs do not count towards picking a frame', () => {
    document.body.innerHTML = `
      <form><input type="hidden" name="a"><input type="HIDDEN" name="b"><input type="hidden"></form>`;
    expect(countFormFields(document)).toBe(0);
  });

  it('visible inputs, selects, textareas and file inputs count', () => {
    document.body.innerHTML = `
      <form><input type="text"><input><select></select><textarea></textarea></form>
      <input type="file">`;
    expect(countFormFields(document)).toBe(5);
  });
});

describe('third-party frame warning', () => {
  it('names the origins in plain words', () => {
    expect(thirdPartyFrameWarning(['https://chat.widget.example'])).toBe(
      'The form may be in a third-party frame (https://chat.widget.example); not filled.',
    );
    expect(blockedFrameLogs(['https://a.example'])).toEqual([
      {
        field: 'Third-party frame',
        value: 'https://a.example',
        status: 'skipped',
        skipReason: 'form is in a third-party frame (https://a.example); not filled',
      },
    ]);
  });
});
