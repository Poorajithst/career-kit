/**
 * Strict visibility for tracker fills. PURA's scanner skips the
 * visibility check for file inputs and multi-option selects, and treats opacity:0,
 * clipped and off-screen fields as visible, so a page could carry invisible EEO or
 * salary selects. A tracker fill only touches fields a person can see; anything
 * else is reported as unmatched with reason `hidden`.
 *
 * Styled widgets hide the real control behind a visible proxy. Radios and checkboxes
 * count as visible through their own <label>; file inputs through their <label> or
 * their drop-zone container. Selects and text fields must be visible themselves.
 */
import type { ScanResult, WidgetType } from '@/lib/autofill/types';

/** Anything 1px or less on a side is the "visually hidden" pattern. */
const MIN_SIDE_PX = 2;
/** Proxy containers checked above a file input. */
const FILE_PROXY_DEPTH = 3;

const LABEL_PROXY_WIDGETS = new Set<WidgetType>([
  'radio-group',
  'checkbox',
  'checkbox-group',
  'workday-virtualized-checkbox',
]);

function parentOf(el: Element): Element | null {
  if (el.parentElement) return el.parentElement;
  const root = el.getRootNode();
  return root instanceof ShadowRoot ? root.host : null;
}

function hiddenByAncestor(el: Element): boolean {
  for (let node: Element | null = el; node; node = parentOf(node)) {
    if (node.getAttribute('aria-hidden') === 'true') return true;
    if (node.hasAttribute('hidden') || node.hasAttribute('inert')) return true;
    const style = getComputedStyle(node);
    if (style.display === 'none' || style.contentVisibility === 'hidden') return true;
    if (Number.parseFloat(style.opacity) === 0) return true;
  }
  return false;
}

function hasVisibleBox(el: Element): boolean {
  const rect = el.getBoundingClientRect();
  if (rect.width < MIN_SIDE_PX || rect.height < MIN_SIDE_PX) return false;
  // Inside the document: positive right/bottom once scrolled (off-screen tricks use -9999px).
  return rect.right + window.scrollX > 0 && rect.bottom + window.scrollY > 0;
}

/** Visible to a person: rendered, not transparent, not aria-hidden/inert, with a real box. */
export function isTrulyVisible(el: Element): boolean {
  if (el instanceof HTMLInputElement && el.type === 'hidden') return false;
  if (hiddenByAncestor(el)) return false;
  const visibility = getComputedStyle(el).visibility;
  if (visibility === 'hidden' || visibility === 'collapse') return false;
  return hasVisibleBox(el);
}

function labelsOf(el: Element): Element[] {
  const own = el instanceof HTMLInputElement ? Array.from(el.labels ?? []) : [];
  const wrapping = el.closest('label');
  return wrapping && !own.includes(wrapping) ? [...own, wrapping] : own;
}

function fileProxies(el: Element): Element[] {
  const out = labelsOf(el);
  let node = parentOf(el);
  for (let i = 0; node && i < FILE_PROXY_DEPTH && node !== document.body; i++) {
    out.push(node);
    node = parentOf(node);
  }
  return out;
}

/**
 * The control itself may be transparent, tiny or display:none (styled widgets), but
 * no ancestor may hide it, and one of its proxies must be truly visible.
 */
function proxyVisible(el: Element, proxies: Element[]): boolean {
  if (isTrulyVisible(el)) return true;
  const parent = parentOf(el);
  if (parent && hiddenByAncestor(parent)) return false;
  return proxies.some((p) => isTrulyVisible(p));
}

/** Whether a tracker fill may touch this scanned field. */
export function isFillVisible(field: ScanResult): boolean {
  const el = field.element;
  if (field.widgetType === 'file-upload') return proxyVisible(el, fileProxies(el));
  if (LABEL_PROXY_WIDGETS.has(field.widgetType)) {
    const controls = field.groupElements?.length ? field.groupElements : [el];
    return controls.some((c) => proxyVisible(c, labelsOf(c)));
  }
  return isTrulyVisible(el);
}
