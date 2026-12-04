/**
 * Page check before an approved auto-submit (contract §9 "Auto-submit (kit-1.4)",
 * page-check rules). Read-only: it reports what the page shows and changes nothing.
 * The service worker decides from this report (with the last fill report) whether a
 * press may follow; the content script never talks to the tracker.
 *
 * - Form root: the <form> holding the most visible fields; no such form → document.body.
 * - Submit controls: visible submit buttons / inputs, a button without `type` inside a
 *   <form>, or a button / [role=button] named like Submit (normalised text).
 * - CAPTCHA (D6): a visible CAPTCHA iframe or widget anywhere in the document; the
 *   invisible reCAPTCHA badge (`size=invisible`, `.grecaptcha-badge`) does not count.
 * - Required: visible fields with `required`, `aria-required="true"` or a label / legend
 *   ending in `*`, each with whether it is empty.
 * - Attestations: fields whose label / legend reads like a legal attestation.
 */
import { resolveLabel, safeText } from '@/lib/autofill/scanners/shared';
import type { ScanResult, WidgetType } from '@/lib/autofill/types';
import { normalizeMatch } from '@/lib/tracker/normalize';
import { isFillVisible, isTrulyVisible } from '@/lib/tracker/visibility';

export interface RequiredField {
  label: string;
  empty: boolean;
}

export interface PageCheck {
  captcha: boolean;
  required: RequiredField[];
  attestations: string[];
  submitControls: number;
}

const CAPTCHA_SRC =
  /recaptcha|hcaptcha|challenges\.cloudflare\.com|turnstile|arkoselabs|funcaptcha/i;
const CAPTCHA_WIDGETS = '.h-captcha, .cf-turnstile, .g-recaptcha:not([data-size="invisible"])';
const CAPTCHA_BADGE = '.grecaptcha-badge';

const SUBMIT_NAMES = new Set([
  'submit',
  'submit application',
  'submit your application',
  'apply',
  'apply now',
  'send application',
]);

const ATTESTATION =
  /\b(i certify|i attest|i hereby|i acknowledge|i affirm|i agree|i understand that|under penalty|true,? (and|&) (complete|correct|accurate)|electronic signature|e-?signature|signature)\b/i;

/** Input types that are not fields a person answers. */
const NOT_FIELDS = new Set(['hidden', 'submit', 'button', 'reset', 'image']);

type Kind = 'text' | 'select' | 'file' | 'radio' | 'checkbox';

/** One question on the page: a single control, or a radio / checkbox group. */
interface Field {
  kind: Kind;
  controls: HTMLElement[];
  /** Raw label / legend text, trimmed. */
  label: string;
}

// ── fields ──────────────────────────────────────────────────────────────────

function kindOf(el: Element): Kind | null {
  if (el instanceof HTMLSelectElement) return 'select';
  if (el instanceof HTMLTextAreaElement) return 'text';
  if (!(el instanceof HTMLInputElement) || NOT_FIELDS.has(el.type)) return null;
  if (el.type === 'radio' || el.type === 'checkbox' || el.type === 'file') return el.type;
  return 'text';
}

/** The container a radio or checkbox belongs to as a group, or null when it stands alone. */
function groupKey(el: HTMLInputElement, root: Element): Element | string | null {
  if (el.type === 'radio' && el.name) return `radio:${el.name}`;
  // A `required` checkbox must itself be checked, so it is its own field.
  if (el.type === 'checkbox' && el.required) return null;
  const box = el.closest('fieldset, [role="radiogroup"], [role="group"]');
  if (!box || !root.contains(box)) return null;
  const optional = el.type === 'checkbox' ? ':not([required])' : '';
  const peers = box.querySelectorAll(`input[type="${el.type}"]${optional}`);
  return peers.length > 1 ? box : null;
}

function widgetOf(field: Field): WidgetType {
  const map: Record<Kind, WidgetType> = {
    text: 'plain-text',
    select: 'native-select',
    file: 'file-upload',
    radio: 'radio-group',
    checkbox: field.controls.length > 1 ? 'checkbox-group' : 'checkbox',
  };
  return map[field.kind];
}

/** Mira's strict-fill visibility, so a field the fill treats as hidden is hidden here too. */
function isVisibleField(field: Field): boolean {
  const scan: ScanResult = {
    label: field.label,
    category: null,
    widgetType: widgetOf(field),
    ats: 'generic',
    element: field.controls[0]!,
    groupElements: field.controls,
  };
  return isFillVisible(scan);
}

function labelOf(kind: Kind, controls: HTMLElement[]): string {
  const first = controls[0]!;
  if (kind === 'file') return resolveLabel(first, { fileMode: true }).trim();
  if (controls.length > 1 || kind === 'radio') {
    return resolveLabel(first, { preferQuestion: true }).trim();
  }
  return resolveLabel(first).trim();
}

/** The visible fields inside `root`, in document order, radio / checkbox groups as one. */
function collectFields(root: Element): Field[] {
  const groups = new Map<Element | string, { kind: Kind; controls: HTMLElement[] }>();
  const order: Array<{ kind: Kind; controls: HTMLElement[] }> = [];
  for (const el of root.querySelectorAll<HTMLElement>('input, select, textarea')) {
    const kind = kindOf(el);
    if (!kind) continue;
    const key =
      (kind === 'radio' || kind === 'checkbox') && el instanceof HTMLInputElement
        ? groupKey(el, root)
        : null;
    const existing = key !== null ? groups.get(key) : undefined;
    if (existing) {
      existing.controls.push(el);
      continue;
    }
    const entry = { kind, controls: [el] };
    if (key !== null) groups.set(key, entry);
    order.push(entry);
  }
  return order
    .map(({ kind, controls }) => ({ kind, controls, label: labelOf(kind, controls) }))
    .filter(isVisibleField);
}

// ── form root and Submit controls ───────────────────────────────────────────

/** The <form> holding the most visible fields (first on a tie); none → document.body. */
export function formRoot(doc: Document): HTMLElement {
  let best: HTMLElement | null = null;
  let most = 0;
  for (const form of doc.querySelectorAll('form')) {
    const n = collectFields(form).length;
    if (n > most) {
      best = form;
      most = n;
    }
  }
  return best ?? doc.body;
}

function isSubmitControl(el: Element): boolean {
  if (el instanceof HTMLInputElement) return el.type === 'submit';
  const isButton = el instanceof HTMLButtonElement;
  if (isButton) {
    const type = el.getAttribute('type');
    if (type === null && el.closest('form')) return true;
    if (type?.trim().toLowerCase() === 'submit') return true;
  }
  if (!isButton && el.getAttribute('role') !== 'button') return false;
  return SUBMIT_NAMES.has(normalizeMatch(el.textContent ?? ''));
}

/** The visible Submit controls inside the form root, deduplicated, in document order. */
export function findSubmitControls(doc: Document): HTMLElement[] {
  const root = formRoot(doc);
  const seen = new Set<HTMLElement>();
  for (const el of root.querySelectorAll<HTMLElement>('button, input, [role="button"]')) {
    if (!seen.has(el) && isSubmitControl(el) && isTrulyVisible(el)) seen.add(el);
  }
  return [...seen];
}

// ── CAPTCHA ─────────────────────────────────────────────────────────────────

function isLiveCaptcha(el: Element): boolean {
  return !el.closest(CAPTCHA_BADGE) && isTrulyVisible(el);
}

/** A visible CAPTCHA anywhere in the document (D6); the invisible reCAPTCHA badge is not one. */
export function hasVisibleCaptcha(doc: Document): boolean {
  for (const frame of doc.querySelectorAll('iframe')) {
    const src = frame.getAttribute('src') ?? '';
    if (CAPTCHA_SRC.test(src) && !src.includes('size=invisible') && isLiveCaptcha(frame)) {
      return true;
    }
  }
  return Array.from(doc.querySelectorAll(CAPTCHA_WIDGETS)).some(isLiveCaptcha);
}

// ── required and attestations ───────────────────────────────────────────────

/** The text a styled combobox shows for its chosen value (React Select and look-alikes). */
function comboboxShownValue(el: HTMLElement): string {
  const container =
    el.closest('.select, [class*="select__control"]')?.closest('.select') ??
    el.closest('[class*="select"]');
  const shown = container?.querySelector(
    '[class*="single-value"], [class*="singleValue"], [class*="multi-value"], [class*="multiValue"]',
  );
  return shown?.textContent?.trim() ?? '';
}

function isEmpty(field: Field): boolean {
  const el = field.controls[0]!;
  switch (field.kind) {
    case 'radio':
    case 'checkbox':
      return !field.controls.some((c) => (c as HTMLInputElement).checked);
    case 'file':
      return !((el as HTMLInputElement).files?.length ?? 0);
    case 'select':
      return (el as HTMLSelectElement).value.trim() === '';
    case 'text': {
      if ((el as HTMLInputElement).value.trim() !== '') return false;
      return el.getAttribute('role') !== 'combobox' || comboboxShownValue(el) === '';
    }
  }
}

function isRequired(field: Field): boolean {
  if (field.label.endsWith('*')) return true;
  const marked = (el: Element | null) =>
    !!el && (el.hasAttribute('required') || el.getAttribute('aria-required') === 'true');
  if (field.controls.some(marked)) return true;
  return marked(field.controls[0]!.closest('[role="radiogroup"], [role="group"]'));
}

/** The field's own label / legend, then each option's own label (group options). */
function attestationTexts(field: Field): string[] {
  const texts = [field.label];
  const legend = field.controls[0]!.closest('fieldset')?.querySelector('legend');
  if (legend) texts.push(safeText(legend));
  if (field.kind === 'radio' || field.kind === 'checkbox') {
    for (const c of field.controls) {
      const own = c.closest('label') ?? (c as HTMLInputElement).labels?.[0];
      if (own) texts.push(safeText(own, c));
    }
  }
  return texts;
}

function attestationOf(field: Field): string | null {
  const hit = attestationTexts(field).find((t) => ATTESTATION.test(t));
  if (hit === undefined) return null;
  const choice = field.kind === 'radio' || field.kind === 'checkbox';
  return choice || isEmpty(field) ? normalizeMatch(hit) : null;
}

/** What the page shows before an approved press. Reads the page; changes nothing. */
export function checkPage(doc: Document): PageCheck {
  const fields = collectFields(formRoot(doc));
  const required = fields
    .filter(isRequired)
    .map((f) => ({ label: normalizeMatch(f.label), empty: isEmpty(f) }));
  const attestations = [
    ...new Set(fields.map(attestationOf).filter((a): a is string => a !== null)),
  ];
  return {
    captcha: hasVisibleCaptcha(doc),
    required,
    attestations,
    submitControls: findSubmitControls(doc).length,
  };
}
