/**
 * "Looks like the form was sent" (contract §3.5, §9). This only highlights the
 * side panel's "I submitted this" button; it never marks anything submitted. Only
 * the user's confirmed click on that button POSTs `/submitted`.
 */
const SUBMITTED_WORDS =
  /(confirmation|thank[-_]?you|thanks|submitted|application[-_]?received|success)/i;

/** True when the URL's path or query (not host, not fragment) reads like a confirmation page. */
export function looksSubmitted(url: string): boolean {
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return false;
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return false;
  return SUBMITTED_WORDS.test(`${parsed.pathname}${parsed.search}`);
}
