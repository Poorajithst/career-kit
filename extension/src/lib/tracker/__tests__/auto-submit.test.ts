import type { PageCheck } from '@/lib/submit/page-check';
import {
  AUTO_SUBMIT_ATS,
  AUTO_SUBMIT_DELAY_MS,
  CONFIRM_WINDOW_MS,
  MAX_FILL_AGE_MS,
  STOP_MESSAGES,
  decide,
  type StopReason,
} from '../auto-submit';
import type { TabRecord } from '../tab-state';
import type { PacketSummary } from '../types';
import match200 from './fixtures/match-200.json';

const URL = 'https://job-boards.greenhouse.io/example-research/jobs/1234500001';
const DOC = 'DOC-1';
const FILLED_AT = 1_000_000;
const NOW = FILLED_AT + 30_000;

function record(over: Partial<TabRecord> = {}): TabRecord {
  return {
    packet: { ...(match200.packet as PacketSummary), status: 'approved' },
    pageUrl: URL,
    unmatched: [],
    reportSaved: true,
    submitHint: false,
    frame: { frameId: 0, documentId: DOC },
    filledAt: FILLED_AT,
    automation: { auto_submit: true, daily_cap: 5, used_today: 0, eligible: true },
    filled: [
      { label: 'First Name', category: 'firstName', source: 'static-map' },
      { label: 'Email', category: 'email', source: 'static-map' },
      { label: 'Resume/CV', category: 'resume', source: 'static-map' },
    ],
    ...over,
  };
}

function check(over: Partial<PageCheck> = {}): PageCheck {
  return {
    captcha: false,
    required: [
      { label: 'first name', empty: false },
      { label: 'email', empty: false },
      { label: 'resumecv', empty: false },
    ],
    attestations: [],
    submitControls: 1,
    ...over,
  };
}

const run = (
  r: TabRecord,
  c: PageCheck = check(),
  over: Partial<Parameters<typeof decide>[0]> = {},
) => decide({ record: r, tabUrl: URL, documentId: DOC, now: NOW, check: c, ...over });

describe('auto-submit constants', () => {
  it('match the plan', () => {
    expect(AUTO_SUBMIT_ATS).toEqual(['greenhouse', 'lever', 'ashby']);
    expect(AUTO_SUBMIT_DELAY_MS).toBe(10_000);
    expect(CONFIRM_WINDOW_MS).toBe(30_000);
    expect(MAX_FILL_AGE_MS).toBe(120_000);
  });

  it('the already-claimed message (R12)', () => {
    expect(STOP_MESSAGES['already-claimed']).toBe(
      'PURA already pressed Submit for this packet. Check the form and submit it yourself.',
    );
  });

  it('every stop message ends with the hand-over sentence', () => {
    for (const message of Object.values(STOP_MESSAGES)) {
      expect(message).toMatch(/Check the form and submit it yourself\.$/);
    }
    expect(Object.keys(STOP_MESSAGES).sort()).toEqual(
      [
        'off',
        'not-approved',
        'ats',
        'cap',
        'report',
        'page-changed',
        'stale',
        'captcha',
        'required-empty',
        'not-from-packet',
        'attestation',
        'resume',
        'submit-control',
        'already-claimed',
        'cancelled',
        'tracker',
      ].sort(),
    );
  });
});

describe('decide', () => {
  it('a clean input goes', () => {
    expect(run(record())).toEqual({ go: true });
  });

  const automation = (over: Partial<NonNullable<TabRecord['automation']>>) => ({
    auto_submit: true,
    daily_cap: 5,
    used_today: 0,
    eligible: true,
    ...over,
  });
  const packet = (over: Partial<PacketSummary>) => ({ ...record().packet, ...over });

  const cases: Array<[StopReason, () => ReturnType<typeof decide>]> = [
    ['off', () => run(record({ automation: automation({ auto_submit: false }) }))],
    ['off', () => run(record({ automation: undefined }))],
    ['not-approved', () => run(record({ packet: packet({ status: 'ready' }) }))],
    ['not-approved', () => run(record({ packet: packet({ status: 'prefilled' }) }))],
    ['ats', () => run(record({ packet: packet({ ats: 'workday' }) }))],
    ['cap', () => run(record({ automation: automation({ eligible: false, used_today: 5 }) }))],
    ['report', () => run(record({ reportSaved: false }))],
    ['report', () => run(record({ replyLost: true }))],
    ['page-changed', () => run(record(), check(), { tabUrl: `${URL}?step=2` })],
    ['page-changed', () => run(record(), check(), { documentId: 'DOC-2' })],
    ['page-changed', () => run(record(), check(), { documentId: null })],
    ['page-changed', () => run(record({ frame: undefined }))],
    ['stale', () => run(record(), check(), { now: FILLED_AT + MAX_FILL_AGE_MS + 1 })],
    ['stale', () => run(record({ filledAt: undefined }))],
    ['captcha', () => run(record(), check({ captcha: true }))],
    [
      'required-empty',
      () =>
        run(record(), check({ required: [...check().required, { label: 'city', empty: true }] })),
    ],
    [
      'not-from-packet',
      () =>
        run(record(), check({ required: [...check().required, { label: 'city', empty: false }] })),
    ],
    [
      'not-from-packet',
      () =>
        run(
          record({
            filled: [
              ...record().filled!,
              { label: 'Pronouns', category: 'pronouns', source: 'ml' },
            ],
          }),
          check({ required: [...check().required, { label: 'pronouns', empty: false }] }),
        ),
    ],
    [
      'attestation',
      () => run(record(), check({ attestations: ['i certify that the above is true'] })),
    ],
    [
      'resume',
      () =>
        run(
          record({
            filled: [
              { label: 'First Name', category: 'firstName', source: 'static-map' },
              { label: 'Email', category: 'email', source: 'static-map' },
              { label: 'Resume/CV', category: 'coverLetter', source: 'static-map' },
            ],
          }),
        ),
    ],
    ['submit-control', () => run(record(), check({ submitControls: 0 }))],
    ['submit-control', () => run(record(), check({ submitControls: 2 }))],
  ];

  it.each(cases)('stops with %s', (stop, go) => {
    expect(go()).toEqual({ go: false, stop });
  });

  it('Review Focus 4: the URL changed → page-changed, before any page finding', () => {
    expect(run(record(), check({ captcha: true }), { tabUrl: `${URL}#reload` })).toEqual({
      go: false,
      stop: 'page-changed',
    });
  });

  it('Review Focus 4: the documentId changed → page-changed', () => {
    expect(run(record(), check(), { documentId: 'OTHER-DOC' })).toEqual({
      go: false,
      stop: 'page-changed',
    });
  });

  it('the first hit wins (off before every other stop)', () => {
    const broken = record({
      automation: automation({ auto_submit: false, eligible: false }),
      packet: packet({ status: 'ready', ats: 'workday' }),
      reportSaved: false,
    });
    expect(run(broken, check({ captcha: true, submitControls: 0 }))).toEqual({
      go: false,
      stop: 'off',
    });
  });

  it('a required label matches a filled label with its marker, case and punctuation', () => {
    const r = record({
      filled: [
        { label: 'First Name *', category: 'firstName', source: 'static-map' },
        { label: 'Email ✱', category: 'email', source: 'heuristic' },
        { label: 'Resume/CV', category: 'resume', source: 'static-map' },
      ],
    });
    expect(run(r)).toEqual({ go: true });
  });

  it("a required label longer than PURA's 120-character log label matches on the prefix", () => {
    const long =
      'Please describe in a few sentences why you are interested in this role at Example Research Institute and what you would bring to the team';
    expect(long.length).toBeGreaterThan(120);
    const logged = `${long.slice(0, 117)}...`;
    const pageLabel = long.toLowerCase().replace(/[^a-z0-9\s]/g, '');
    const r = record({
      filled: [...record().filled!, { label: logged, category: 'custom', source: 'answer-bank' }],
    });
    const c = check({ required: [...check().required, { label: pageLabel, empty: false }] });
    expect(run(r, c)).toEqual({ go: true });
  });

  it('a short label ending in "..." is not treated as truncated', () => {
    const r = record({
      filled: [...record().filled!, { label: 'City...', category: 'city', source: 'static-map' }],
    });
    const c = check({
      required: [...check().required, { label: 'city of residence', empty: false }],
    });
    expect(run(r, c)).toEqual({ go: false, stop: 'not-from-packet' });
  });
});
