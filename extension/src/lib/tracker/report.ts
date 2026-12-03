/**
 * Fill logs → the contract §3.4 fill report.
 *
 * Every string here is page-derived (labels, option text read back from the page),
 * and it ends up stored in the tracker and shown in its web UI, so it is treated as untrusted.
 * So each one is stripped of control and bidi characters and length-capped, lists are
 * capped, and the whole body stays well under the tracker's request cap. Anything cut
 * is flagged in-band with a final `unmatched` marker item (the contract allows no
 * extra keys). A file field reports the file name only, never bytes.
 */
import { dedupeLogs } from '@/lib/autofill/pipeline';
import type { FieldResult } from '@/lib/autofill/types';
import type { FillReport, FillSource, FilledItem, UnmatchedItem, UnmatchedReason } from './types';

export const MAX_LABEL = 200;
export const MAX_VALUE = 200;
export const MAX_CATEGORY = 60;
export const MAX_URL = 2048;
export const MAX_REPORT_ITEMS = 500;
/** Request body ceiling in UTF-8 bytes; the tracker's cap is 256 KB. */
export const MAX_REPORT_BYTES = 120 * 1024;
export const TRUNCATED_LABEL = '(report truncated: more fields than fit; check the page)';

const NO_LABEL = '(no label)';

const SOURCES = new Set<FillSource>([
  'static-map',
  'options',
  'heuristic',
  'ml',
  'answer-bank',
  'rescan',
]);

const UNMATCHED_SKIPS = new Set<string>(['no-value', 'wrong-type', 'file-on-text', 'hidden']);
const FAIL_REASONS = new Set<string>([
  'no-option-match',
  'no-dropdown',
  'select-failed',
  'element-error',
]);

/* eslint-disable no-control-regex */
const LINE_BREAKS = /[\t\n\v\f\r\u0085\u2028\u2029]/g;
const CONTROLS = /[\u0000-\u001f\u007f-\u009f\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]/g;
/* eslint-enable no-control-regex */

/** Strip control/bidi/zero-width characters, collapse whitespace, cap the length. */
export function cleanText(text: string, max: number): string {
  return text
    .replace(LINE_BREAKS, ' ')
    .replace(CONTROLS, '')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, max)
    .trim();
}

function cleanCategory(category: string | undefined): string | null {
  const c = cleanText(category ?? '', MAX_CATEGORY);
  return c || null;
}

/** A Mira StoredFile JSON (resume blob) becomes its file name. */
function fileName(value: string): string | null {
  if (!value.startsWith('{') || !value.includes('"data":')) return null;
  try {
    const name = (JSON.parse(value) as { name?: unknown }).name;
    return typeof name === 'string' ? name : 'file';
  } catch {
    return 'file';
  }
}

function toFilled(log: FieldResult): FilledItem {
  const name = fileName(log.value);
  return {
    label: cleanText(log.field, MAX_LABEL) || NO_LABEL,
    category: cleanCategory(log.category),
    value: cleanText(name ?? log.value, MAX_VALUE),
    source: log.source && SOURCES.has(log.source) ? log.source : null,
  };
}

function unmatchedReason(log: FieldResult): UnmatchedReason | null {
  if (log.status === 'failed') {
    return log.failReason && FAIL_REASONS.has(log.failReason) ? log.failReason : 'element-error';
  }
  if (log.status === 'skipped' && log.skipReason && UNMATCHED_SKIPS.has(log.skipReason)) {
    return log.skipReason as UnmatchedReason;
  }
  return null;
}

const utf8Length = (value: unknown) => new TextEncoder().encode(JSON.stringify(value)).length;

/** Keep whole items, unmatched first (what the user must fill), within the byte budget. */
function fitBudget(report: FillReport): FillReport {
  const marker: UnmatchedItem = { label: TRUNCATED_LABEL, category: null, reason: 'no-value' };
  let used = utf8Length({ ...report, filled: [], unmatched: [marker] });
  const take = <T>(items: T[]): T[] => {
    const kept: T[] = [];
    for (const item of items) {
      const size = utf8Length(item) + 1;
      if (used + size > MAX_REPORT_BYTES) break;
      used += size;
      kept.push(item);
    }
    return kept;
  };
  const unmatched = take(report.unmatched);
  const filled = take(report.filled);
  return { url: report.url, filled, unmatched: [...unmatched, marker] };
}

export function buildFillReport(logs: FieldResult[], url: string): FillReport {
  const filled: FilledItem[] = [];
  const unmatched: UnmatchedItem[] = [];
  for (const log of dedupeLogs(logs)) {
    if (log.status === 'filled') {
      filled.push(toFilled(log));
      continue;
    }
    const reason = unmatchedReason(log);
    if (!reason) continue;
    const label = cleanText(log.field, MAX_LABEL) || NO_LABEL;
    unmatched.push({ label, category: cleanCategory(log.category), reason });
  }
  const report: FillReport = { url: url.slice(0, MAX_URL), filled, unmatched };
  const capped = filled.length > MAX_REPORT_ITEMS || unmatched.length > MAX_REPORT_ITEMS;
  if (!capped && utf8Length(report) <= MAX_REPORT_BYTES) return report;
  return fitBudget({
    url: report.url,
    filled: filled.slice(0, MAX_REPORT_ITEMS),
    unmatched: unmatched.slice(0, MAX_REPORT_ITEMS - 1),
  });
}
