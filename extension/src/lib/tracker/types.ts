/**
 * Tracker ↔ extension contract types (autofill-contract.md).
 * Field names are exactly the contract's §3–§5 names.
 */

export type PacketStatus = 'draft' | 'ready' | 'approved' | 'prefilled' | 'submitted' | 'abandoned';

export type Ats =
  | 'greenhouse'
  | 'lever'
  | 'ashby'
  | 'workday'
  | 'icims'
  | 'eightfold'
  | 'google'
  | 'amazon'
  | 'other';

export type WorkArrangementLabel = 'Remote' | 'Hybrid' | 'On-site';

/** Contract §5.1. Values in tracker form (booleans, digit strings, PURA option labels). */
export interface StandardAnswers {
  workAuthorization?: boolean;
  sponsorshipNeeded?: boolean;
  willingToRelocate?: boolean;
  needsRelocationAssistance?: boolean;
  willingToTravel?: boolean;
  workArrangement?: WorkArrangementLabel[];
  salaryMin?: string;
  salaryMax?: string;
  earliestStartMonth?: number;
  earliestStartYear?: number;
  noticePeriod?: string;
  visaType?: string;
  securityClearance?: string;
}

/** Contract §5.2. */
export interface CustomAnswer {
  match: string;
  answer: string;
}

export interface TrackerWorkEntry {
  company: string;
  title: string;
  location: string;
  startMonth: number;
  startYear: number;
  current: boolean;
  endMonth?: number;
  endYear?: number;
  description?: string;
}

export interface TrackerLanguageEntry {
  language: string;
  proficiency: 'Native' | 'Fluent' | 'Advanced' | 'Intermediate' | 'Basic';
}

export interface TrackerEducationEntry {
  school: string;
  degree: string;
  fieldOfStudy: string;
  gradYear: number;
  gradMonth?: number;
}

/** Contract §4 identity keys (what `/packets/match` returns under `profile`). */
export interface TrackerIdentity {
  firstName: string;
  lastName: string;
  preferredName?: string;
  email: string;
  phone: string;
  address1?: string;
  address2?: string;
  city: string;
  state?: string;
  zipCode?: string;
  country: string;
  linkedin?: string;
  portfolio?: string;
  phoneDeviceType?: 'Mobile' | 'Landline';
  workExperience?: TrackerWorkEntry[];
  education?: TrackerEducationEntry[];
  languages?: TrackerLanguageEntry[];
}

/** Contract §4: the whole `GET /profile` payload. */
export interface TrackerProfile extends TrackerIdentity {
  version: 1;
  approved: boolean;
  standard?: StandardAnswers;
  custom?: CustomAnswer[];
}

export interface PacketResume {
  filename: string;
  sha256: string;
  size: number;
  url: string;
}

export interface PacketSummary {
  id: number;
  posting_id: number;
  status: PacketStatus;
  ats: Ats;
  generic: boolean;
  employer: string;
  title: string;
  apply_url: string;
  match_key: string;
  account_email: string | null;
  prepared_at: string;
  prefilled_at: string | null;
  approved_at: string | null;
  /** The last time PURA pressed Submit for this packet (any approval), else null (kit-1.4). */
  pressed_at: string | null;
  resume: PacketResume;
}

/** Contract §3.2 `automation` block (kit-1.4). */
export interface Automation {
  auto_submit: boolean;
  daily_cap: number;
  used_today: number;
  eligible: boolean;
}

/** Contract §3.2 200 `data`. */
export interface PacketMatch {
  packet: PacketSummary;
  profile: TrackerIdentity;
  answers: { standard: StandardAnswers; custom: CustomAnswer[] };
  automation: Automation;
}

/** Contract §3.2 409 `ambiguous_match` candidate. */
export interface Candidate {
  packet_id: number;
  posting_id: number;
  employer: string;
  title: string;
  status: PacketStatus;
  ats: Ats;
  prepared_at: string;
}

/**
 * Contract §2 `unmatched[].reason`, plus `hidden` (fork): a field the
 * page keeps invisible is never filled by a tracker fill. See report.ts.
 */
export type UnmatchedReason =
  | 'no-value'
  | 'no-option-match'
  | 'no-dropdown'
  | 'select-failed'
  | 'element-error'
  | 'wrong-type'
  | 'file-on-text'
  | 'hidden';

export type FillSource = 'static-map' | 'options' | 'heuristic' | 'ml' | 'answer-bank' | 'rescan';

export interface FilledItem {
  label: string;
  category: string | null;
  value: string;
  source: FillSource | null;
}

export interface UnmatchedItem {
  label: string;
  category: string | null;
  reason: UnmatchedReason;
}

/** Contract §3.4 request body. */
export interface FillReport {
  url: string;
  filled: FilledItem[];
  unmatched: UnmatchedItem[];
}

export interface PrefilledAck {
  packet_id: number;
  status: 'prefilled' | 'approved';
  prefilled_at: string;
  runs: number;
}

/** Contract §3.6 200 `data`. */
export interface ClaimAck {
  packet_id: number;
  claimed_at: string;
  used_today: number;
  daily_cap: number;
  already_claimed: boolean;
}

export interface SubmittedAck {
  packet_id: number;
  posting_id: number;
  application_id: number;
  status: 'submitted';
  submitted_at: string;
  sha256: string;
  sent_copy: string;
  already_submitted: boolean;
}

export type TrackerErrorKind =
  | 'offline'
  | 'unauthorized'
  | 'not_found'
  | 'conflict'
  | 'validation'
  | 'server';

export type TrackerError = {
  ok: false;
  kind: TrackerErrorKind;
  status: number;
  code: string;
  message: string;
  data?: unknown;
};

export type TrackerResult<T> = { ok: true; data: T } | TrackerError;

export interface ResumeDownload {
  bytes: Uint8Array;
  sha256Header: string;
  filename: string;
}
