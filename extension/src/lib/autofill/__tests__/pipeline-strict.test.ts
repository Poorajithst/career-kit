/**
 * Strict (tracker) fills through the real pipeline (fork, contract §5): hidden fields
 * are never filled and are reported as `hidden`;
 * Mira's per-question defaults (`hearAbout: LinkedIn`, link gates answered "No",
 * `hasDegreeIn`) never apply; custom answers use the strict matcher without ML.
 */
import { fillPage } from '../pipeline';
import type { FieldResult } from '../types';

vi.mock('../bridge', () => ({
  bridgeSetText: vi.fn(async (el: HTMLElement, text: string) => {
    if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
      el.value = text;
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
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
    if (el instanceof HTMLSelectElement) {
      el.value = value;
      el.dispatchEvent(new Event('change', { bubbles: true }));
    }
    return true;
  }),
  bridgeSetTextNoBlur: vi.fn(async (el: HTMLElement, text: string) => {
    if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) el.value = text;
    return true;
  }),
  bridgeSetComboboxValue: vi.fn(async () => true),
  bridgeClickButtonGroup: vi.fn(async () => true),
  bridgeKeyDown: vi.fn(async () => true),
  bridgeGetSelectState: vi.fn(async () => null),
  bridgeSetSelectValue: vi.fn(async () => false),
  isBridgeReady: vi.fn(() => true),
  initBridge: vi.fn(),
}));

const LAYOUT = ['offsetParent', 'offsetWidth', 'offsetHeight'] as const;
const saved = LAYOUT.map((k) => Object.getOwnPropertyDescriptor(HTMLElement.prototype, k));
const savedRect = Element.prototype.getBoundingClientRect;
const sendMessage = vi.fn(async (message: { type: string }) =>
  message.type === 'ML_MATCH_ANSWERS' ? { matches: [] } : {},
);

beforeAll(() => {
  const values = {
    offsetParent(this: HTMLElement) {
      return this.parentElement ?? document.body;
    },
    offsetWidth: () => 100,
    offsetHeight: () => 20,
  };
  for (const k of LAYOUT) {
    Object.defineProperty(HTMLElement.prototype, k, { get: values[k], configurable: true });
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
  sendMessage.mockClear();
  globalThis.chrome = {
    ...globalThis.chrome,
    runtime: { ...globalThis.chrome?.runtime, sendMessage },
  } as unknown as typeof chrome;
});

afterEach(() => {
  document.body.innerHTML = '';
});

function select(id: string, label: string, options: string[], style = ''): string {
  const opts = options.map((o) => `<option value="${o}">${o}</option>`).join('');
  return `<label for="${id}">${label}</label><select id="${id}" style="${style}">${opts}</select>`;
}

function buildForm(): void {
  document.body.innerHTML = `<form>
    <label for="first">First Name</label><input id="first" type="text">
    ${select('auth', 'Are you legally authorized to work in the United States?', ['', 'Yes', 'No'], 'display:none')}
    ${select('hear', 'How did you hear about us?', ['Select...', 'LinkedIn', 'Other'])}
    ${select('gh', 'Do you have a GitHub profile to share?', ['Select...', 'Yes', 'No'])}
    ${select('deg', 'Do you have a Master’s degree in Computer Science?', ['Select...', 'Yes', 'No'])}
    <label for="fav">What is your favorite project you have shipped?</label><textarea id="fav"></textarea>
    <label for="hid">Tell us about yourself</label><textarea id="hid" style="opacity:0"></textarea>
  </form>`;
}

const FILL_MAP = { firstName: 'Jordan', workAuth: 'Yes' };
const BANK = [
  { question: 'favorite project', answer: 'The tracker' },
  { question: 'tell us about yourself', answer: 'Hidden answer' },
];
const value = (id: string) =>
  (document.getElementById(id) as HTMLInputElement | HTMLSelectElement).value;
const byLabel = (logs: FieldResult[], text: string) => logs.filter((l) => l.field.includes(text));

describe('fillPage strict (tracker fill)', () => {
  it('fills visible fields, never hidden ones, and applies no Mira default', async () => {
    buildForm();
    const result = await fillPage(FILL_MAP, BANK, undefined, { mlDisabled: true, strict: true });

    expect(value('first')).toBe('Jordan');
    expect(value('auth')).toBe('');
    expect(value('hear')).toBe('Select...');
    expect(value('gh')).toBe('Select...');
    expect(value('deg')).toBe('Select...');
    expect(value('fav')).toBe('The tracker');
    expect(value('hid')).toBe('');

    const auth = byLabel(result.logs, 'legally authorized');
    expect(auth.map((l) => [l.status, l.skipReason])).toEqual([['skipped', 'hidden']]);
    const hid = byLabel(result.logs, 'Tell us about yourself');
    expect(hid.map((l) => l.skipReason)).toEqual(['hidden']);
    expect(byLabel(result.logs, 'hear about').every((l) => l.status !== 'filled')).toBe(true);

    const mlAnswers = sendMessage.mock.calls.filter(([m]) => m.type === 'ML_MATCH_ANSWERS');
    expect(mlAnswers).toEqual([]);
  });

  it('non-strict keeps upstream behaviour (control)', async () => {
    buildForm();
    await fillPage(FILL_MAP, BANK, undefined, { mlDisabled: true });
    expect(value('auth')).toBe('Yes');
    expect(value('hear')).toBe('LinkedIn');
    expect(value('gh')).toBe('No');
    expect(value('hid')).toBe('Hidden answer');
  });
});
