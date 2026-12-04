/**
 * The one approved Submit press (contract §9 "Auto-submit (kit-1.4)"). Reached only
 * from the content script's SUBMIT_PRESS handler, which the service worker sends after
 * every stop has passed and the tracker granted the claim for an approved packet.
 *
 * It re-checks the two things the page can change in the meantime (a CAPTCHA appeared,
 * the Submit control count changed), then clicks the single control, as a person would.
 * It never calls the form's submit or requestSubmit method and dispatches no synthetic event:
 * the page's own click handling submits the form. no-submit.test.ts pins this file as
 * the only one in src/lib/submit that clicks.
 */
import { findSubmitControls, hasVisibleCaptcha } from './page-check';

export interface PressResult {
  pressed: boolean;
  reason?: 'captcha' | 'submit-control';
}

function isDisabled(el: HTMLElement): boolean {
  const own = (el as HTMLButtonElement | HTMLInputElement).disabled === true;
  return own || el.getAttribute('aria-disabled') === 'true';
}

export function pressSubmit(doc: Document): PressResult {
  if (hasVisibleCaptcha(doc)) return { pressed: false, reason: 'captcha' };
  const controls = findSubmitControls(doc);
  if (controls.length !== 1) return { pressed: false, reason: 'submit-control' };
  const control = controls[0]!;
  if (isDisabled(control)) return { pressed: false, reason: 'submit-control' };
  control.click();
  return { pressed: true };
}
