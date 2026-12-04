/**
 * No submit except the approved path (contract §3.5, §9 "Auto-submit (kit-1.4)").
 * Nothing in the extension clicks, submits or presses Enter on an employer form,
 * with one exception: the content script's `SUBMIT_PRESS` handler calls `pressSubmit`
 * (src/lib/submit/press.ts), which clicks the page's single Submit control for a
 * packet the user approved. Only `service.ts` POSTs `/submitted`.
 *
 * 1. Static: the tracker code paths (service worker and side panel) contain no click /
 *    submit / requestSubmit / synthetic key event at all; the service worker never
 *    touches a page.
 * 2. Static: src/lib/submit holds exactly one `.click(`, in press.ts, and no
 *    `.submit(` / `.requestSubmit(`; `pressSubmit(` is called once, in content.ts's
 *    `SUBMIT_PRESS` branch; the service worker sends `SUBMIT_PRESS` once, in its
 *    auto-submit flow, after the claim.
 * 3. Dynamic: a strict (tracker) fill through the real pipeline on a form with submit
 *    controls never submits the form and never clicks a submit control.
 */
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { fillPage } from '@/lib/autofill/pipeline';

vi.mock('@/lib/autofill/bridge', () => ({
  bridgeSetText: vi.fn(async (el: HTMLElement, text: string) => {
    if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
      el.value = text;
      el.dispatchEvent(new Event('input', { bubbles: true }));
    }
    return true;
  }),
  bridgeClick: vi.fn(async (el: HTMLElement) => {
    el.click();
    return true;
  }),
  bridgeSetChecked: vi.fn(async (el: HTMLElement, checked: boolean) => {
    if (el instanceof HTMLInputElement) el.checked = checked;
    return true;
  }),
  bridgeSetSelect: vi.fn(async (el: HTMLElement, value: string) => {
    if (el instanceof HTMLSelectElement) el.value = value;
    return true;
  }),
  bridgeSetTextNoBlur: vi.fn(async () => true),
  bridgeSetComboboxValue: vi.fn(async () => true),
  bridgeClickButtonGroup: vi.fn(async () => true),
  bridgeKeyDown: vi.fn(async () => true),
  bridgeGetSelectState: vi.fn(async () => null),
  bridgeSetSelectValue: vi.fn(async () => false),
  isBridgeReady: vi.fn(() => true),
  initBridge: vi.fn(),
}));

/** Tracker code paths: every non-test module in src/lib/tracker plus the side-panel pieces. */
const TRACKER_UI = [
  'src/hooks/use-tracker.ts',
  'src/components/tracker-panel.tsx',
  'src/components/tracker-settings.tsx',
];

function trackerFiles(): string[] {
  const lib = readdirSync('src/lib/tracker')
    .filter((f) => /\.tsx?$/.test(f))
    .map((f) => join('src/lib/tracker', f));
  return [...lib, ...TRACKER_UI];
}

const FORBIDDEN: Array<[string, RegExp]> = [
  ['click()', /\.click\s*\(/],
  ['submit()', /\.(?:submit|requestSubmit)\s*\(/],
  ['synthetic event', /\bdispatchEvent\s*\(|new\s+(?:Keyboard|Mouse|Submit|Pointer)Event\b/],
  ['Enter key', /['"`]Enter['"`]|keyCode\s*:\s*13\b/],
];

describe('no auto-submit: tracker code paths (static)', () => {
  it('the scan covers the tracker modules', () => {
    const files = trackerFiles();
    expect(files).toContain('src/lib/tracker/service.ts');
    expect(files).toContain('src/lib/tracker/execute.ts');
    expect(files).toContain('src/lib/tracker/fill.ts');
    for (const f of TRACKER_UI) expect(() => readFileSync(f)).not.toThrow();
  });

  it.each(FORBIDDEN)('no %s in any tracker module', (_name, pattern) => {
    const hits = trackerFiles().filter((f) => pattern.test(readFileSync(f, 'utf8')));
    expect(hits).toEqual([]);
  });

  it('the only /submitted POST is the client call reached from TRACKER_SUBMITTED', () => {
    const callers = trackerFiles().filter((f) => /\.postSubmitted\(/.test(readFileSync(f, 'utf8')));
    expect(callers).toEqual(['src/lib/tracker/service.ts']);
    const service = readFileSync('src/lib/tracker/service.ts', 'utf8');
    expect(service.match(/\.postSubmitted\(/g)).toHaveLength(1);
    expect(service).toMatch(/case 'TRACKER_SUBMITTED':\s*return submit\(m\.packetId\);/);
  });
});

/** Every non-test source file under `dir`, recursively. */
function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return name === '__tests__' ? [] : sourceFiles(path);
    return /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name) ? [path] : [];
  });
}

const count = (text: string, pattern: RegExp) =>
  (text.match(new RegExp(pattern.source, 'g')) ?? []).length;

describe('the one approved submit path (static)', () => {
  const SUBMIT_DIR = 'src/lib/submit';
  const content = readFileSync('src/entrypoints/content.ts', 'utf8');

  it('the scan covers the submit modules', () => {
    expect(sourceFiles(SUBMIT_DIR)).toEqual(
      expect.arrayContaining(['src/lib/submit/page-check.ts', 'src/lib/submit/press.ts']),
    );
  });

  it('src/lib/submit holds exactly one .click(, in press.ts', () => {
    const hits = sourceFiles(SUBMIT_DIR).flatMap((f) =>
      Array(count(readFileSync(f, 'utf8'), /\.click\s*\(/)).fill(f),
    );
    expect(hits).toEqual(['src/lib/submit/press.ts']);
  });

  it.each(FORBIDDEN.filter(([name]) => name !== 'click()'))(
    'no %s in src/lib/submit',
    (_name, pattern) => {
      const hits = sourceFiles(SUBMIT_DIR).filter((f) => pattern.test(readFileSync(f, 'utf8')));
      expect(hits).toEqual([]);
    },
  );

  it("'SUBMIT_PRESS' appears only in the content script and the service worker", () => {
    const hits = sourceFiles('src').filter((f) =>
      readFileSync(f, 'utf8').includes("'SUBMIT_PRESS'"),
    );
    expect(hits.sort()).toEqual(['src/entrypoints/content.ts', 'src/lib/tracker/service.ts']);
  });

  it("the service worker sends 'SUBMIT_PRESS' once, inside the auto-submit flow, after the claim", () => {
    const service = readFileSync('src/lib/tracker/service.ts', 'utf8');
    expect(count(service, /'SUBMIT_PRESS'/)).toBe(1);
    const start = service.indexOf('async function doAutoSubmit(');
    expect(start).toBeGreaterThan(-1);
    const end = service.indexOf('\n  }\n', start);
    const flow = service.slice(start, end);
    expect(flow).toContain("'SUBMIT_PRESS'");
    expect(flow.indexOf('.claim(')).toBeGreaterThan(-1);
    expect(flow.indexOf('.claim(')).toBeLessThan(flow.indexOf("'SUBMIT_PRESS'"));
  });

  it('pressSubmit is called only from content.ts, once, inside the SUBMIT_PRESS branch', () => {
    const callers = sourceFiles('src').filter((f) =>
      /\bpressSubmit\s*\(/.test(readFileSync(f, 'utf8')),
    );
    expect(callers.sort()).toEqual(['src/entrypoints/content.ts', 'src/lib/submit/press.ts']);
    expect(count(readFileSync('src/lib/submit/press.ts', 'utf8'), /\bpressSubmit\s*\(/)).toBe(1);
    expect(readFileSync('src/lib/submit/press.ts', 'utf8')).toMatch(
      /export function pressSubmit\s*\(/,
    );
    expect(count(content, /\bpressSubmit\s*\(/)).toBe(1);
    expect(content).toMatch(
      /if \(message\.type === 'SUBMIT_PRESS'\) \{\s*sendResponse\(pressSubmit\(document\)\);\s*return true;\s*\}/,
    );
  });

  it('SUBMIT_CHECK only reads the page', () => {
    expect(content).toMatch(
      /if \(message\.type === 'SUBMIT_CHECK'\) \{\s*sendResponse\(checkPage\(document\)\);\s*return true;\s*\}/,
    );
  });
});

describe('no auto-submit: strict fill on a real form (dynamic)', () => {
  // happy-dom has no layout; strict fills skip zero-size fields, so give every element a box.
  const LAYOUT = ['offsetParent', 'offsetWidth', 'offsetHeight'] as const;
  const saved = LAYOUT.map((k) => Object.getOwnPropertyDescriptor(HTMLElement.prototype, k));
  const savedRect = Element.prototype.getBoundingClientRect;
  beforeAll(() => {
    const get = {
      offsetParent(this: HTMLElement) {
        return this.parentElement ?? document.body;
      },
      offsetWidth: () => 100,
      offsetHeight: () => 20,
    };
    for (const k of LAYOUT) {
      Object.defineProperty(HTMLElement.prototype, k, { get: get[k], configurable: true });
    }
    Element.prototype.getBoundingClientRect = () =>
      ({
        x: 10,
        y: 10,
        left: 10,
        top: 10,
        width: 100,
        height: 20,
        right: 110,
        bottom: 30,
      }) as DOMRect;
  });
  afterAll(() => {
    LAYOUT.forEach((k, i) => {
      if (saved[i]) Object.defineProperty(HTMLElement.prototype, k, saved[i]!);
    });
    Element.prototype.getBoundingClientRect = savedRect;
  });

  beforeEach(() => {
    globalThis.chrome = {
      ...globalThis.chrome,
      runtime: { ...globalThis.chrome?.runtime, sendMessage: vi.fn(async () => ({})) },
    } as unknown as typeof chrome;
  });
  afterEach(() => {
    document.body.innerHTML = '';
    vi.restoreAllMocks();
  });

  it('fills fields but never submits the form or clicks a submit control', async () => {
    document.body.innerHTML = `<form id="app" action="/apply">
      <label for="first">First Name</label><input id="first" type="text">
      <label for="email">Email</label><input id="email" type="email">
      <fieldset><legend>Are you legally authorized to work in the United States?</legend>
        <label><input type="radio" name="auth" value="Yes">Yes</label>
        <label><input type="radio" name="auth" value="No">No</label></fieldset>
      <label for="why">Are you open to working in-person?</label><textarea id="why"></textarea>
      <button id="go" type="submit">Submit application</button>
      <input id="go2" type="submit" value="Send">
      <button id="next" type="button">Next</button>
    </form>`;
    const form = document.getElementById('app') as HTMLFormElement;
    const submitted = vi.fn((e: Event) => e.preventDefault());
    form.addEventListener('submit', submitted);
    const clicked: string[] = [];
    for (const id of ['go', 'go2', 'next']) {
      document.getElementById(id)!.addEventListener('click', () => clicked.push(id));
    }
    const submitSpy = vi.spyOn(HTMLFormElement.prototype, 'submit');
    const requestSpy = vi.spyOn(HTMLFormElement.prototype, 'requestSubmit');

    await fillPage(
      { firstName: 'Jordan', email: 'p@example.com', workAuth: 'Yes' },
      [{ question: 'are you open to working in-person', answer: 'Yes' }],
      undefined,
      { mlDisabled: true, strict: true },
    );

    expect((document.getElementById('first') as HTMLInputElement).value).toBe('Jordan');
    // The radio is set by a click (bridgeClick), so the run did click inside this form.
    expect((document.querySelector('input[value="Yes"]') as HTMLInputElement).checked).toBe(true);
    expect(submitted).not.toHaveBeenCalled();
    expect(submitSpy).not.toHaveBeenCalled();
    expect(requestSpy).not.toHaveBeenCalled();
    expect(clicked).toEqual([]);
  });
});
