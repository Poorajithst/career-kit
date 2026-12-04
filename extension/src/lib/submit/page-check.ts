/**
 * Page check before an approved auto-submit (contract §9 "Auto-submit (kit-1.4)",
 * page-check rules). Read-only: it reports what the page shows and changes nothing.
 * The service worker decides from this report (with the last fill report) whether a
 * press may follow; the content script never talks to the tracker.
 *
 * - Form root (submit controls only): the <form> holding the most fields on the page, at
 *   least 2; document.body when no form qualifies or more fields sit outside any form.
 * - Submit controls: visible submit buttons / inputs, a button without `type` inside a
 *   <form>, or a button / [role=button] named like Submit (normalised text).
 * - CAPTCHA (D6): a visible CAPTCHA iframe or widget anywhere in the document; the
 *   invisible reCAPTCHA badge (`size=invisible`, `.grecaptcha-badge`) does not count.
 * - Required (whole document): fields on the page with `required`, `aria-required="true"`
 *   or a `*` / `✱` at the end of any of their labels, each with whether it is empty.
 *   "On the page" includes controls hidden behind a visible styled widget.
 * - Attestations (whole document): fields whose label / legend reads like a legal attestation.
 */
import { resolveLabel, safeText } from '@/lib/autofill/scanners/shared';
import { normalizeMatch } from '@/lib/tracker/normalize';
import { isTrulyVisible } from '@/lib/tracker/visibility';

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

/** Containers above a control checked for a visible box (styled-widget proxies). */
const PROXY_DEPTH = 3;
/** Anything 1px or less on a side is the "visually hidden" pattern (as in visibility.ts). */
const MIN_SIDE_PX = 2;

function parentOf(el: Element): Element | null {
  if (el.parentElement) return el.parentElement;
  const root = el.getRootNode();
  return root instanceof ShadowRoot ? root.host : null;
}

/** An ancestor (not the control itself) takes it off the page. */
function hiddenByAncestor(el: Element): boolean {
  for (let node = parentOf(el); node; node = parentOf(node)) {
    if (node.hasAttribute('hidden')) return true;
    const style = getComputedStyle(node);
    if (style.display === 'none') return true;
    if (style.visibility === 'hidden' || style.visibility === 'collapse') return true;
  }
  return false;
}

function hasVisibleBox(el: Element): boolean {
  const rect = el.getBoundingClientRect();
  if (rect.width < MIN_SIDE_PX || rect.height < MIN_SIDE_PX) return false;
  return rect.right + window.scrollX > 0 && rect.bottom + window.scrollY > 0;
}

function ownLabels(el: HTMLElement): Element[] {
  const own = Array.from((el as HTMLInputElement).labels ?? []);
  const wrapping = el.closest('label');
  return wrapping && !own.includes(wrapping) ? [...own, wrapping] : own;
}

/**
 * R8: a control is on the page when no ancestor hides it and it, its label, or a
 * container up to PROXY_DEPTH levels up has a visible box. The control itself may be
 * display:none, transparent or clipped (select2 / Chosen, styled inputs): a person
 * answers it through the visible widget next to it.
 */
function isControlShown(el: HTMLElement): boolean {
  if (hiddenByAncestor(el)) return false;
  const proxies: Element[] = [el, ...ownLabels(el)];
  let node = parentOf(el);
  for (let i = 0; node && i < PROXY_DEPTH && node !== el.ownerDocument.body; i++) {
    proxies.push(node);
    node = parentOf(node);
  }
  return proxies.some(hasVisibleBox);
}

function isShownField(field: Field): boolean {
  return field.controls.some(isControlShown);
}

function labelOf(kind: Kind, controls: HTMLElement[]): string {
  const first = controls[0]!;
  if (kind === 'file') return resolveLabel(first, { fileMode: true }).trim();
  if (controls.length > 1 || kind === 'radio') {
    return resolveLabel(first, { preferQuestion: true }).trim();
  }
  return resolveLabel(first).trim();
}

/** The fields on the page inside `root`, in document order, radio / checkbox groups as one. */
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
    .filter(isShownField);
}

// ── form root and Submit controls ───────────────────────────────────────────

/** A form needs at least this many visible fields to be the root. */
const MIN_ROOT_FIELDS = 2;

/**
 * R7: the <form> holding the most visible fields (first on a tie, at least
 * MIN_ROOT_FIELDS); document.body when no form qualifies or when the visible fields
 * outside any form outnumber those in the best form.
 */
export function formRoot(doc: Document): HTMLElement {
  const perForm = new Map<HTMLFormElement | null, number>();
  for (const field of collectFields(doc.body)) {
    const form = field.controls[0]!.closest('form');
    perForm.set(form, (perForm.get(form) ?? 0) + 1);
  }
  let best: HTMLFormElement | null = null;
  let most = MIN_ROOT_FIELDS - 1;
  for (const form of doc.querySelectorAll('form')) {
    const n = perForm.get(form) ?? 0;
    if (n > most) {
      best = form;
      most = n;
    }
  }
  if (!best || (perForm.get(null) ?? 0) > most) return doc.body;
  return best;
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

/** R6: a label whose trimmed text ends with `*` or Lever's `✱` (U+2731) marks a required field. */
const REQUIRED_MARKER = /[*\u2731]$/u;

function textsByIds(doc: Document, ids: string | null | undefined): Element[] {
  if (!ids) return [];
  return ids
    .split(/\s+/)
    .map((id) => (id ? doc.getElementById(id) : null))
    .filter((el): el is HTMLElement => el !== null);
}

/**
 * I1: every place a required marker can sit: label[for], the wrapping label, the
 * fieldset legend, the aria-labelledby target (own or the group's) and Lever's
 * .application-label. The resolved label is checked by the caller.
 */
function labelSources(el: HTMLElement): string[] {
  const doc = el.ownerDocument;
  const sources: Element[] = [...ownLabels(el)];
  if (el.id) sources.push(...doc.querySelectorAll(`label[for="${CSS.escape(el.id)}"]`));
  const legend = el.closest('fieldset')?.querySelector('legend');
  if (legend) sources.push(legend);
  sources.push(...textsByIds(doc, el.getAttribute('aria-labelledby')));
  const group = el.closest('[role="group"][aria-labelledby], [role="radiogroup"][aria-labelledby]');
  sources.push(...textsByIds(doc, group?.getAttribute('aria-labelledby')));
  const lever = el
    .closest('.application-question, .custom-question')
    ?.querySelector('.application-label');
  if (lever) sources.push(lever);
  return sources.map((s) => safeText(s, el));
}

function hasRequiredMarker(field: Field): boolean {
  const texts = [field.label, ...field.controls.flatMap(labelSources)];
  return texts.some((t) => REQUIRED_MARKER.test(t.trim()));
}

function isRequired(field: Field): boolean {
  if (hasRequiredMarker(field)) return true;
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
  // R7: required fields and attestations count wherever they are on the page.
  const fields = collectFields(doc.body);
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
