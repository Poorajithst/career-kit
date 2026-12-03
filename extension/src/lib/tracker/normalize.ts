/**
 * Text normalization shared by the custom-answer filter (to-fill.ts) and the strict
 * answer-bank matcher (pipeline.ts). Mirrors the tracker (`engine/autofill.py`
 * `_eeo_normalize`, `is_eeo_text`) so both sides agree on what a match is.
 */

/** Contract §5.2 after NFKC: lower case, drop everything but [a-z0-9\s], collapse spaces, trim. */
export function normalizeMatch(text: string): string {
  return text
    .normalize('NFKC')
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

/** A custom `match` with fewer letters/digits than this after normalization is ignored (it would match too much). */
export const MIN_MATCH_LENGTH = 3;

/** A normalized match long enough to mean something: never "" or "a b" (match-everything). */
export function isUsableMatch(normalized: string): boolean {
  return normalized.replace(/ /g, '').length >= MIN_MATCH_LENGTH;
}

const EEO_WORDS = [
  'gender',
  'race',
  'racial',
  'ethnic',
  'ethnicity',
  'hispanic',
  'latino',
  'latinx',
  'veteran',
  'disab',
  'disability',
  'sexual orientation',
  'orientation',
  'transgender',
  'gender identity',
  'pronoun',
  'lgbt',
];

/**
 * True when `text` names an EEO topic: an EEO word in the normalized text or in its
 * space-stripped form ("g e n d e r"), or a word starting with "sex" ("Essex" is fine).
 */
export function isEeoText(text: string): boolean {
  const norm = normalizeMatch(text);
  const flat = norm.replace(/ /g, '');
  if (EEO_WORDS.some((w) => norm.includes(w) || flat.includes(w.replace(/ /g, '')))) return true;
  return /\bsex/.test(norm);
}
