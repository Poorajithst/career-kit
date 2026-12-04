/**
 * Auto-submit decision (contract §9 "Auto-submit (kit-1.4)"). Pure: the service worker
 * gathers the tab's fill record, the tab URL, the frame's current documentId and the
 * page's SUBMIT_CHECK report, and `decide` says go or names the first stop.
 *
 * No claim is made and nothing is pressed unless every check here passed; the service
 * worker then claims the slot and only after that sends SUBMIT_PRESS (service.ts).
 */
import { z } from 'zod';
import type { PageCheck } from '@/lib/submit/page-check';
import { normalizeMatch } from './normalize';
import type { TabRecord } from './tab-state';
import type { Ats } from './types';

/** Single-page forms only (D2); same list as `engine/automation.py`. */
export const AUTO_SUBMIT_ATS: readonly Ats[] = ['greenhouse', 'lever', 'ashby'];
/** The side panel's countdown before the run starts (D3). */
export const AUTO_SUBMIT_DELAY_MS = 10_000;
/** A confirmation page within this window after the press is logged as `mode: auto` (D5). */
export const CONFIRM_WINDOW_MS = 30_000;
/** A fill older than this is not submitted. */
export const MAX_FILL_AGE_MS = 120_000;

export type StopReason =
  | 'off'
  | 'not-approved'
  | 'ats'
  | 'cap'
  | 'report'
  | 'page-changed'
  | 'stale'
  | 'captcha'
  | 'required-empty'
  | 'not-from-packet'
  | 'attestation'
  | 'resume'
  | 'submit-control'
  | 'already-claimed'
  | 'cancelled'
  | 'tracker';

const YOURS = 'Check the form and submit it yourself.';

export const STOP_MESSAGES: Record<StopReason, string> = {
  off: `Auto-submit is off in your settings; Mira did not submit. ${YOURS}`,
  'not-approved': `This packet is not approved for auto-submit (or it was rebuilt); Mira did not submit. ${YOURS}`,
  ats: `Auto-submit works only on Greenhouse, Lever and Ashby forms; Mira did not submit. ${YOURS}`,
  cap: `Today's auto-submit cap is used up; Mira did not submit. ${YOURS}`,
  report: `The tracker did not save this fill's report; Mira did not submit. ${YOURS}`,
  'page-changed': `The page changed or reloaded after the fill; Mira did not submit. ${YOURS}`,
  stale: `The fill is more than two minutes old; Mira did not submit. ${YOURS}`,
  captcha: `The page shows a CAPTCHA, and Mira never solves one; Mira did not submit. ${YOURS}`,
  'required-empty': `A required field is empty; Mira did not submit. ${YOURS}`,
  'not-from-packet': `A required field was not filled from your packet or profile; Mira did not submit. ${YOURS}`,
  attestation: `The page asks for a legal attestation your profile does not answer; Mira did not submit. ${YOURS}`,
  resume: `The fill did not attach the packet's resume; Mira did not submit. ${YOURS}`,
  'submit-control': `Mira could not find exactly one Submit button; it did not submit. ${YOURS}`,
  'already-claimed': `Mira already pressed Submit for this packet. ${YOURS}`,
  cancelled: `Auto-submit cancelled; Mira did not submit. ${YOURS}`,
  tracker: `The tracker did not grant the submit; Mira did not submit. ${YOURS}`,
};

export type Decision = { go: true } | { go: false; stop: StopReason };

export interface DecideInput {
  record: TabRecord;
  tabUrl: string;
  /** The record's frame's documentId now, or null when it could not be read. */
  documentId: string | null;
  now: number;
  check: PageCheck;
}

/** Mira's fill log cuts a label longer than 120 characters to 117 plus "...". */
const LOG_LABEL_MAX = 120;
const LOG_ELLIPSIS = '...';

/** A fill-report label as `checkPage` reports labels: normalised, marker stripped. */
function reportLabel(raw: string): { norm: string; truncated: boolean } {
  const truncated = raw.length === LOG_LABEL_MAX && raw.endsWith(LOG_ELLIPSIS);
  const body = truncated ? raw.slice(0, -LOG_ELLIPSIS.length) : raw;
  return { norm: normalizeMatch(body.trim().replace(/[*✱]\s*$/u, '')), truncated };
}

/** Same label, or the page label starts with a label Mira's log truncated. */
function sameLabel(page: string, report: { norm: string; truncated: boolean }): boolean {
  if (!report.norm) return false;
  return report.truncated ? page.startsWith(report.norm) : page === report.norm;
}

/** D8 and §6.5: every required field was filled from the packet or profile, never by a guess. */
function fromPacket(record: TabRecord, check: PageCheck): boolean {
  const filled = (record.filled ?? []).map((f) => ({ ...reportLabel(f.label), source: f.source }));
  return check.required.every(({ label }) => {
    const hits = filled.filter((f) => sameLabel(label, f));
    return hits.length > 0 && hits.every((f) => f.source !== 'ml');
  });
}

/** The first stop in contract order, or go. */
export function decide({ record, tabUrl, documentId, now, check }: DecideInput): Decision {
  const stop = (reason: StopReason): Decision => ({ go: false, stop: reason });
  const automation = record.automation;
  if (!automation?.auto_submit) return stop('off');
  if (record.packet.status !== 'approved') return stop('not-approved');
  if (!AUTO_SUBMIT_ATS.includes(record.packet.ats)) return stop('ats');
  if (!automation.eligible) return stop('cap');
  if (!record.reportSaved || record.replyLost) return stop('report');
  if (tabUrl !== record.pageUrl || !record.frame || documentId !== record.frame.documentId) {
    return stop('page-changed');
  }
  if (record.filledAt === undefined || now - record.filledAt > MAX_FILL_AGE_MS) {
    return stop('stale');
  }
  if (check.captcha) return stop('captcha');
  if (check.required.some((f) => f.empty)) return stop('required-empty');
  if (!fromPacket(record, check)) return stop('not-from-packet');
  if (check.attestations.length > 0) return stop('attestation');
  if (!(record.filled ?? []).some((f) => f.category === 'resume')) return stop('resume');
  if (check.submitControls !== 1) return stop('submit-control');
  return { go: true };
}

/** The content script's SUBMIT_CHECK reply; anything else counts as an unreachable page. */
export const pageCheckSchema = z.object({
  captcha: z.boolean(),
  required: z.array(z.object({ label: z.string().max(5000), empty: z.boolean() })).max(2000),
  attestations: z.array(z.string().max(5000)).max(2000),
  submitControls: z.number().int().min(0),
});

/** The content script's SUBMIT_PRESS reply. */
export const pressReplySchema = z.object({
  pressed: z.boolean(),
  reason: z.enum(['captcha', 'submit-control']).optional(),
});

/** A check that stops at the first page finding, for when the page could not be read. */
export const UNREADABLE_PAGE: PageCheck = {
  captcha: true,
  required: [],
  attestations: [],
  submitControls: 0,
};
