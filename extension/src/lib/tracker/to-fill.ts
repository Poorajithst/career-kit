/**
 * Tracker match → Mira fill map (contract §5, §9).
 *
 * The fill map is Mira's own `profileToFillMap` on a profile built from the match,
 * then filtered twice: a key must be on the contract §9 allow-list AND the tracker
 * data behind it must be present. So Mira's guessed defaults (`hearAbout: LinkedIn`,
 * `consent: Yes`, `startDate: Immediately`, `relocationAssistance: No`, EEO keys, ...)
 * never reach a tracker fill.
 */
import { profileToFillMap } from '@/lib/autofill/profile-map';
import {
  NOTICE_PERIOD_OPTIONS,
  SECURITY_CLEARANCE_OPTIONS,
  VISA_TYPE_OPTIONS,
  type FieldOption,
} from '@/lib/field-options';
import { profileSchema, type AnswerEntry, type Profile } from '@/lib/schema';
import { isEeoText, isUsableMatch, normalizeMatch } from './normalize';
import type { CustomAnswer, PacketMatch, StandardAnswers, TrackerIdentity } from './types';

/** Contract §9 allow-list, verbatim and in contract order. */
export const TRACKER_FILL_KEYS: readonly string[] = Object.freeze([
  'firstName',
  'lastName',
  'fullName',
  'preferredName',
  'email',
  'phone',
  'phoneDigits',
  'phoneCountryCode',
  'phoneDeviceType',
  'address1',
  'address2',
  'city',
  'state',
  'zipCode',
  'country',
  'location',
  'locatedInUS',
  'linkedin',
  'portfolio',
  'profileLinks',
  'websiteUrl',
  'company',
  'jobTitle',
  'workLocation',
  'workStartDate',
  'workStartMonth',
  'workStartYear',
  'currentRole',
  'school',
  'degree',
  'fieldOfStudy',
  'eduGradMonth',
  'eduGradYear',
  'graduationDate',
  'workAuth',
  'sponsorship',
  'relocate',
  'canWorkFromLocation',
  'relocationAssistance',
  'willingToTravel',
  'workArrangement',
  'salaryMin',
  'salaryMax',
  'salaryRange',
  'noticePeriod',
  'startDate',
  'visaType',
  'securityClearance',
  'resume',
]);

type Source = (m: PacketMatch) => boolean;

const filled = (v: unknown) =>
  v !== undefined && v !== null && v !== '' && !(Array.isArray(v) && v.length === 0);
const id =
  (...keys: (keyof TrackerIdentity)[]): Source =>
  (m) =>
    keys.some((k) => filled(m.profile[k]));
const std =
  (...keys: (keyof StandardAnswers)[]): Source =>
  (m) =>
    keys.some((k) => filled(m.answers.standard[k]));
/** A label-valued answer counts only when it is an exact Mira option label. */
const option =
  (key: 'noticePeriod' | 'visaType' | 'securityClearance', options: FieldOption[]): Source =>
  (m) =>
    optionIndex(options, m.answers.standard[key]) >= 0;
const work: Source = (m) => !!m.profile.workExperience?.[0];
const edu: Source = (m) => !!m.profile.education?.[0];

/** Which tracker data each fill-map key needs. A key with no entry never survives. */
const KEY_SOURCES: Readonly<Record<string, Source>> = {
  firstName: id('firstName'),
  lastName: id('lastName'),
  fullName: id('firstName', 'lastName'),
  preferredName: id('preferredName'),
  email: id('email'),
  phone: id('phone'),
  phoneDigits: id('phone'),
  phoneCountryCode: id('country'),
  // Mira's own value is the constant 'Mobile' (profile-map), so only a tracker 'Mobile' may fill it.
  phoneDeviceType: (m) => m.profile.phoneDeviceType === 'Mobile',
  address1: id('address1'),
  address2: id('address2'),
  city: id('city'),
  state: id('state'),
  zipCode: id('zipCode'),
  country: id('country'),
  location: id('city'),
  locatedInUS: id('country'),
  linkedin: id('linkedin'),
  portfolio: id('portfolio'),
  profileLinks: id('linkedin', 'portfolio'),
  websiteUrl: id('linkedin', 'portfolio'),
  company: work,
  jobTitle: work,
  workLocation: work,
  workStartDate: work,
  workStartMonth: work,
  workStartYear: work,
  currentRole: work,
  school: edu,
  degree: edu,
  fieldOfStudy: edu,
  eduGradMonth: edu,
  eduGradYear: edu,
  graduationDate: edu,
  workAuth: std('workAuthorization'),
  sponsorship: std('sponsorshipNeeded'),
  relocate: std('willingToRelocate'),
  canWorkFromLocation: std('willingToRelocate'),
  relocationAssistance: std('needsRelocationAssistance'),
  willingToTravel: std('willingToTravel'),
  workArrangement: std('workArrangement'),
  salaryMin: std('salaryMin'),
  salaryMax: std('salaryMax'),
  salaryRange: std('salaryMin'),
  noticePeriod: option('noticePeriod', NOTICE_PERIOD_OPTIONS),
  startDate: (m) => option('noticePeriod', NOTICE_PERIOD_OPTIONS)(m) || std('earliestStartYear')(m),
  visaType: option('visaType', VISA_TYPE_OPTIONS),
  securityClearance: option('securityClearance', SECURITY_CLEARANCE_OPTIONS),
};

/** Exact Mira option label → 0-based index (contract §5.1); anything else is "not set". */
function optionIndex(options: FieldOption[], label: string | undefined): number {
  return label === undefined ? -1 : options.findIndex((o) => o.label === label);
}

function identityFields(p: TrackerIdentity) {
  return {
    firstName: p.firstName,
    lastName: p.lastName,
    preferredName: p.preferredName ?? '',
    email: p.email,
    phone: p.phone,
    address1: p.address1 ?? '',
    address2: p.address2 ?? '',
    city: p.city,
    state: p.state ?? '',
    zipCode: p.zipCode ?? '',
    country: p.country,
    linkedin: p.linkedin ?? '',
    portfolio: p.portfolio ?? '',
    workExperience: (p.workExperience ?? []).map((w) => ({ ...w })),
    education: (p.education ?? []).map((e) => ({ ...e })),
    languages: (p.languages ?? []).map((l) => ({ ...l })),
  };
}

function standardFields(s: StandardAnswers) {
  return {
    workAuthorization: s.workAuthorization,
    sponsorshipNeeded: s.sponsorshipNeeded,
    willingToRelocate: s.willingToRelocate,
    needsRelocationAssistance: s.needsRelocationAssistance,
    willingToTravel: s.willingToTravel,
    workArrangement: s.workArrangement ? [...s.workArrangement] : undefined,
    salaryMin: s.salaryMin,
    salaryMax: s.salaryMax,
    earliestStartMonth: s.earliestStartMonth,
    earliestStartYear: s.earliestStartYear,
    noticePeriod: optionIndex(NOTICE_PERIOD_OPTIONS, s.noticePeriod),
    visaType: optionIndex(VISA_TYPE_OPTIONS, s.visaType),
    securityClearance: optionIndex(SECURITY_CLEARANCE_OPTIONS, s.securityClearance),
  };
}

/**
 * A Mira profile from the match: identity and standard keys picked one by one (no
 * spread, so nothing else rides along), EEO left at "not set" and skipped. Throws a
 * ZodError when the data does not fit Mira's schema (the caller blocks the fill).
 */
export function toMiraProfile(m: PacketMatch): Profile {
  return profileSchema.parse({
    ...identityFields(m.profile),
    ...standardFields(m.answers.standard),
    skipEeo: true,
  });
}

export function buildTrackerFillMap(m: PacketMatch): Record<string, string> {
  const all = profileToFillMap(toMiraProfile(m));
  const out: Record<string, string> = {};
  for (const key of TRACKER_FILL_KEYS) {
    const value = all[key];
    if (value && KEY_SOURCES[key]?.(m)) out[key] = value;
  }
  return out;
}

/**
 * Custom answers → Mira answer bank, order kept (packet entries first, contract §3.2).
 * Entries whose match normalizes to fewer than 3 characters (would match every field)
 * or names an EEO topic are ignored, mirroring the tracker's own validation.
 */
export function customToAnswerBank(custom: CustomAnswer[]): AnswerEntry[] {
  return custom
    .filter((c) => isUsableMatch(normalizeMatch(c.match)))
    .filter((c) => !isEeoText(c.match))
    .filter((c) => c.answer.length > 0)
    .map((c) => ({ question: c.match, answer: c.answer }));
}

function toBase64(bytes: Uint8Array): string {
  const CHUNK = 0x8000;
  let binary = '';
  for (let i = 0; i < bytes.length; i += CHUNK) {
    binary += String.fromCharCode(...bytes.subarray(i, i + CHUNK));
  }
  return btoa(binary);
}

/** Contract §9: the resume as Mira's StoredFile JSON. */
export function resumeToFillValue(bytes: Uint8Array, filename: string): string {
  return JSON.stringify({
    name: filename,
    type: 'application/pdf',
    data: `data:application/pdf;base64,${toBase64(bytes)}`,
  });
}
