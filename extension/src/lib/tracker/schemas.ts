/**
 * Runtime shape checks for tracker responses (contract §3–§5). The tracker is
 * local and trusted, but a response that does not match the contract must fail
 * closed instead of reaching the fill map. Unknown keys are stripped, so an EEO
 * key that somehow reached a response never travels further (defence in depth).
 */
import { z } from 'zod';

const text = (max: number) => z.string().max(max);
export const PHONE_DEVICE_TYPES = ['Mobile', 'Landline'] as const;
export const PROFICIENCIES = ['Native', 'Fluent', 'Advanced', 'Intermediate', 'Basic'] as const;
const ats = z.enum([
  'greenhouse',
  'lever',
  'ashby',
  'workday',
  'icims',
  'eightfold',
  'google',
  'amazon',
  'other',
]);
const status = z.enum(['draft', 'ready', 'approved', 'prefilled', 'submitted', 'abandoned']);
const id = z.number().int().positive();
const month = z.number().int().min(1).max(12);
const year = z.number().int().min(1950).max(2100);

export const standardSchema = z.object({
  workAuthorization: z.boolean().optional(),
  sponsorshipNeeded: z.boolean().optional(),
  willingToRelocate: z.boolean().optional(),
  needsRelocationAssistance: z.boolean().optional(),
  willingToTravel: z.boolean().optional(),
  workArrangement: z
    .array(z.enum(['Remote', 'Hybrid', 'On-site']))
    .max(3)
    .optional(),
  salaryMin: z
    .string()
    .regex(/^[0-9]{1,9}$/)
    .optional(),
  salaryMax: z
    .string()
    .regex(/^[0-9]{1,9}$/)
    .optional(),
  earliestStartMonth: month.optional(),
  earliestStartYear: year.optional(),
  noticePeriod: text(40).optional(),
  visaType: text(40).optional(),
  securityClearance: text(40).optional(),
});

export const customSchema = z.array(z.object({ match: text(200), answer: text(2000) })).max(50);

const workSchema = z.object({
  company: text(200),
  title: text(200),
  location: text(200),
  startMonth: month,
  startYear: year,
  current: z.boolean(),
  endMonth: month.optional(),
  endYear: year.optional(),
  // Workday "Role Description"; same limit as the tracker and PURA's workEntrySchema.
  description: text(2000).optional(),
});

const educationSchema = z.object({
  school: text(200),
  degree: text(100),
  fieldOfStudy: text(100),
  gradYear: year,
  gradMonth: month.optional(),
});

export const identitySchema = z.object({
  firstName: text(100),
  lastName: text(100),
  preferredName: text(100).optional(),
  email: text(255),
  phone: text(20),
  // Workday "Address Line 1/2".
  address1: text(200).optional(),
  address2: text(200).optional(),
  city: text(100),
  state: text(100).optional(),
  zipCode: text(20).optional(),
  // Workday "Phone Device Type" and "Languages"; same labels as the tracker.
  phoneDeviceType: z.enum(PHONE_DEVICE_TYPES).optional(),
  languages: z
    .array(z.object({ language: text(50), proficiency: z.enum(PROFICIENCIES) }))
    .max(20)
    .optional(),
  country: text(100),
  linkedin: text(500).optional(),
  portfolio: text(500).optional(),
  workExperience: z.array(workSchema).max(20).optional(),
  education: z.array(educationSchema).max(20).optional(),
});

export const profileSchema = identitySchema.extend({
  version: z.literal(1),
  approved: z.boolean(),
  standard: standardSchema.optional(),
  custom: customSchema.optional(),
});

const packetSchema = z.object({
  id,
  posting_id: id,
  status,
  ats,
  generic: z.boolean(),
  employer: text(300),
  title: text(300),
  apply_url: text(2048),
  match_key: text(2048),
  account_email: text(255).nullable(),
  prepared_at: text(40),
  prefilled_at: text(40).nullable(),
  approved_at: text(40).nullable(),
  pressed_at: text(40).nullable(),
  resume: z.object({
    filename: text(255),
    sha256: z.string().regex(/^[0-9a-f]{64}$/),
    size: z.number().int().nonnegative(),
    url: text(300),
  }),
});

export const matchSchema = z.object({
  packet: packetSchema,
  profile: identitySchema,
  answers: z.object({ standard: standardSchema, custom: customSchema }),
  automation: z.strictObject({
    auto_submit: z.boolean(),
    daily_cap: z.number().int().min(1).max(10),
    used_today: z.number().int().nonnegative(),
    eligible: z.boolean(),
  }),
});

export const candidatesSchema = z
  .array(
    z.object({
      packet_id: id,
      posting_id: id,
      employer: text(300),
      title: text(300),
      status,
      ats,
      prepared_at: text(40),
    }),
  )
  .min(1)
  .max(50);

export const prefilledAckSchema = z.object({
  packet_id: id,
  status: z.enum(['prefilled', 'approved']),
  prefilled_at: text(40),
  runs: z.number().int().nonnegative(),
});

export const submittedAckSchema = z.object({
  packet_id: id,
  posting_id: id,
  application_id: id,
  status: z.literal('submitted'),
  submitted_at: text(40),
  sha256: z.string().regex(/^[0-9a-f]{64}$/),
  sent_copy: text(1000),
  already_submitted: z.boolean(),
});

export const claimAckSchema = z.object({
  packet_id: id,
  claimed_at: text(40),
  used_today: z.number().int().nonnegative(),
  daily_cap: z.number().int().min(1).max(10),
  already_claimed: z.boolean(),
});

export const envelopeSchema = z.object({
  ok: z.boolean(),
  data: z.unknown(),
  error: z.object({ code: text(100), message: text(2000) }).nullable(),
});
