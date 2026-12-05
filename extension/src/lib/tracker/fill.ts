/**
 * Tracker fill orchestration (contract §3, §9). Service worker only.
 *
 * Fail closed: any tracker error, an ambiguous match, a resume SHA mismatch or data
 * PURA cannot use stops the run before anything reaches the page. There is no
 * fallback to PURA's stored profile.
 */
import type { FillResultSummary } from '@/lib/fill-result';
import type { FieldResult } from '@/lib/autofill/types';
import type { AnswerEntry, EducationEntry, LanguageEntry, WorkEntry } from '@/lib/schema';
import { OFFLINE_MESSAGE, ambiguousCandidates, type TrackerClient } from './client';
import { buildFillReport } from './report';
import { sha256Hex } from './sha';
import {
  buildTrackerFillMap,
  customToAnswerBank,
  resumeToFillValue,
  toMiraProfile,
} from './to-fill';
import type {
  Automation,
  Candidate,
  FillReport,
  PacketMatch,
  PacketSummary,
  TrackerError,
} from './types';

export interface ExecInput {
  fillMap: Record<string, string>;
  answerBank: AnswerEntry[];
  profileData: {
    workExperience: WorkEntry[];
    education: EducationEntry[];
    languages: LanguageEntry[];
    linkedin: string;
    github: string;
    portfolio: string;
  };
  strict: true;
}

export interface ExecResult {
  result: FillResultSummary;
  logs: FieldResult[];
  pageUrl: string;
  error: string | null;
  /** FILL reached the page but no report came back; fields may be partly filled. */
  lostReply?: true;
  /** The frame and document FILL was delivered to (set by the executor). */
  frame?: { frameId: number; documentId: string };
}

export type BlockReason =
  | 'no-token'
  | 'offline'
  | 'unauthorized'
  | 'profile-not-approved'
  | 'profile-invalid'
  | 'no-packet'
  | 'no-open-packet'
  | 'resume-mismatch'
  | 'resume-missing'
  | 'error';

export type Blocked = { kind: 'blocked'; reason: BlockReason; message: string };

export type TrackerOutcome =
  | {
      kind: 'filled';
      packet: PacketSummary;
      report: FillReport;
      exec: ExecResult;
      reportSaved: boolean;
      /** The match's `automation` block (kit-1.4), for the auto-submit decision. */
      automation: Automation;
      /** The page never reported back; the run is recorded with a "fill report lost" item. */
      replyLost?: true;
    }
  | { kind: 'ambiguous'; candidates: Candidate[] }
  | Blocked;

export type LookupResult =
  | { kind: 'matched'; packet: PacketSummary }
  | { kind: 'ambiguous'; candidates: Candidate[] }
  | Blocked;

/** The side panel's fixed blocked messages. Entries with a server part are built in `blocked`. */
export const BLOCKED_MESSAGES = {
  'no-token': 'Paste the tracker token in Settings to use packets.',
  offline: OFFLINE_MESSAGE,
  unauthorized:
    "The tracker rejected the token. Copy it again from me/.autofill_token (not the tracker's Settings page).",
  'profile-not-approved': 'profile.yaml is not approved yet; nothing was filled.',
  'no-packet': 'No packet for this page. Nothing was filled.',
  'resume-mismatch': 'Resume does not match the packet; nothing was filled.',
  'resume-missing': "The packet's resume file is missing; rebuild the packet.",
} as const satisfies Partial<Record<BlockReason, string>>;

export function blocked(reason: keyof typeof BLOCKED_MESSAGES): Blocked {
  return { kind: 'blocked', reason, message: BLOCKED_MESSAGES[reason] };
}

const profileInvalid = (detail: string): Blocked => ({
  kind: 'blocked',
  reason: 'profile-invalid',
  message: `profile.yaml has a problem: ${detail}`,
});

const failure = (message: string): Blocked => ({ kind: 'blocked', reason: 'error', message });

/** A tracker error → the side panel's reason and words (also used by TRACKER_TEST). */
export function blockedFromError(err: TrackerError): Blocked {
  if (err.kind === 'offline') return blocked('offline');
  if (err.kind === 'unauthorized') return blocked('unauthorized');
  switch (err.code) {
    case 'profile_not_approved':
      return blocked('profile-not-approved');
    case 'profile_invalid':
      return profileInvalid(err.message);
    case 'no_packet':
      return blocked('no-packet');
    case 'no_open_packet':
      return {
        kind: 'blocked',
        reason: 'no-open-packet',
        message: `${err.message}. Nothing was filled.`,
      };
    case 'resume_sha_mismatch':
      return blocked('resume-mismatch');
    case 'resume_missing':
      return blocked('resume-missing');
  }
  // The client refused a page it cannot match (not http(s), too long): no request was made.
  if (err.kind === 'validation' && err.status === 0) return blocked('no-packet');
  return failure(`The tracker answered with an error (${err.message}); nothing was filled.`);
}

/** `/packets/match` for the tab; never downloads the resume. */
export async function lookupPacket(client: TrackerClient, tabUrl: string): Promise<LookupResult> {
  const res = await client.matchPacket(tabUrl);
  if (res.ok) return { kind: 'matched', packet: res.data.packet };
  const candidates = ambiguousCandidates(res);
  return candidates ? { kind: 'ambiguous', candidates } : blockedFromError(res);
}

type Prepared = { input: ExecInput } | Blocked;

/** Fill map, answer bank and the Workday experience data, all from the match only. */
function prepareInput(m: PacketMatch): Prepared {
  try {
    const profile = toMiraProfile(m);
    return {
      input: {
        fillMap: buildTrackerFillMap(m),
        answerBank: customToAnswerBank(m.answers.custom),
        profileData: {
          workExperience: profile.workExperience,
          education: profile.education,
          languages: profile.languages,
          linkedin: profile.linkedin,
          github: '',
          portfolio: profile.portfolio,
        },
        strict: true,
      },
    };
  } catch (e) {
    return profileInvalid(e instanceof Error ? e.message.slice(0, 300) : 'unreadable data');
  }
}

/** Download the frozen resume and check its SHA-256 against the packet and the header. */
async function attachResume(
  client: TrackerClient,
  m: PacketMatch,
  input: ExecInput,
): Promise<Prepared> {
  const res = await client.getResume(m.packet.id);
  if (!res.ok) return blockedFromError(res);
  const actual = await sha256Hex(res.data.bytes);
  const expected = m.packet.resume.sha256.toLowerCase();
  if (actual !== expected || res.data.sha256Header !== expected) return blocked('resume-mismatch');
  const resume = resumeToFillValue(res.data.bytes, m.packet.resume.filename);
  return { input: { ...input, fillMap: { ...input.fillMap, resume } } };
}

/** The run is recorded even when the page never reported what it filled. */
export const LOST_REPORT_LABEL = 'fill report lost';

function lostReport(tabUrl: string): FillReport {
  return {
    url: tabUrl.slice(0, 2048),
    filled: [],
    unmatched: [{ label: LOST_REPORT_LABEL, category: null, reason: 'element-error' }],
  };
}

export async function runTrackerFill(deps: {
  client: TrackerClient;
  tabUrl: string;
  packetId?: number;
  /** The packet binds the frame choice (its apply_url origin and its ATS hosts). */
  executeFill: (input: ExecInput, packet: PacketSummary) => Promise<ExecResult>;
}): Promise<TrackerOutcome> {
  const { client, tabUrl } = deps;
  const res = await client.matchPacket(tabUrl, deps.packetId);
  if (!res.ok) {
    const candidates = ambiguousCandidates(res);
    return candidates ? { kind: 'ambiguous', candidates } : blockedFromError(res);
  }
  const m = res.data;
  const base = prepareInput(m);
  if ('kind' in base) return base;
  const prepared = await attachResume(client, m, base.input);
  if ('kind' in prepared) return prepared;

  let exec: ExecResult;
  try {
    exec = await deps.executeFill(prepared.input, m.packet);
  } catch (e) {
    return failure(`The fill stopped: ${e instanceof Error ? e.message : String(e)}`);
  }
  if (exec.lostReply) {
    const report = lostReport(tabUrl);
    const ack = await client.postPrefilled(m.packet.id, report);
    return {
      kind: 'filled',
      packet: m.packet,
      report,
      exec,
      reportSaved: ack.ok,
      automation: m.automation,
      replyLost: true,
    };
  }
  if (exec.error) return failure(exec.error);

  const report = buildFillReport(exec.logs, tabUrl);
  const ack = await client.postPrefilled(m.packet.id, report);
  return {
    kind: 'filled',
    packet: m.packet,
    report,
    exec,
    reportSaved: ack.ok,
    automation: m.automation,
  };
}
