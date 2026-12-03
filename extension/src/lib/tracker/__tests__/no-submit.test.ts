/**
 * No auto-submit (contract §3.5, §9). Nothing in the extension clicks, submits or
 * presses Enter on an employer form. Only the user's
 * confirmed "I submitted this" click in the side panel POSTs `/submitted`.
 *
 * 1. Static: the tracker code paths contain no click / submit / requestSubmit /
 *    synthetic key event at all.
 * 2. Dynamic: a strict (tracker) fill through the real pipeline on a form with submit
 *    controls never submits the form and never clicks a submit control.
 */
import { readFileSync, readdirSync } from 'node:fs';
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
