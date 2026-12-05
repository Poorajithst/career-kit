import {
  TRACKER_FILL_KEYS,
  buildTrackerFillMap,
  customToAnswerBank,
  resumeToFillValue,
  toMiraProfile,
} from '../to-fill';
import type { PacketMatch } from '../types';
import match200 from './fixtures/match-200.json';

const MATCH = match200 as PacketMatch;

function withStandard(standard: PacketMatch['answers']['standard']): PacketMatch {
  return { ...MATCH, answers: { ...MATCH.answers, standard } };
}

function withProfile(profile: Partial<PacketMatch['profile']>): PacketMatch {
  return { ...MATCH, profile: { ...MATCH.profile, ...profile } };
}

/** Contract §9 allow-list, verbatim. */
const CONTRACT_KEYS =
  `firstName lastName fullName preferredName email phone phoneDigits phoneCountryCode phoneDeviceType address1 address2
  city state zipCode
  country location locatedInUS linkedin portfolio profileLinks websiteUrl company jobTitle workLocation workStartDate
  workStartMonth workStartYear currentRole school degree fieldOfStudy eduGradMonth eduGradYear graduationDate workAuth
  sponsorship relocate canWorkFromLocation relocationAssistance willingToTravel workArrangement salaryMin salaryMax
  salaryRange noticePeriod startDate visaType securityClearance resume`.split(/\s+/);

const EEO_KEYS = [
  'gender',
  'transgender',
  'sexualOrientation',
  'race',
  'veteranStatus',
  'disabilityStatus',
  'lgbtq',
  'communities',
  'isHispanic',
  'pronouns',
];

describe('TRACKER_FILL_KEYS', () => {
  it('is the contract §9 list verbatim', () => {
    expect([...TRACKER_FILL_KEYS]).toEqual(CONTRACT_KEYS);
  });

  it('contains no EEO key', () => {
    for (const k of EEO_KEYS) expect(TRACKER_FILL_KEYS).not.toContain(k);
  });
});

describe('buildTrackerFillMap', () => {
  it('drops PURA defaults not backed by tracker data', () => {
    const map = buildTrackerFillMap(MATCH);
    for (const k of [
      'hearAbout',
      'referral',
      'consent',
      'isOver18',
      'ageRange',
      'exportControl',
      'communities',
      'lgbtq',
      'isHispanic',
      'gender',
      'race',
      'veteranStatus',
      'disabilityStatus',
      'pronouns',
      'startDate',
      'relocationAssistance',
      'willingToTravel',
      'smsConsent',
      'workedHereBefore',
      'todayDate',
      'hasDegreeIn',
      'transgender',
      'sexualOrientation',
      'spouseVeteran',
      'accommodationRequest',
      'fullTimeInterest',
      'hasExperience',
      'canProvideDoc',
      'currentlyEnrolled',
      'graduationStatus',
      'resume',
    ]) {
      expect(map, k).not.toHaveProperty(k);
    }
  });

  it('maps standard and identity values', () => {
    const map = buildTrackerFillMap(MATCH);
    expect(map).toMatchObject({
      workAuth: 'Yes',
      sponsorship: 'Yes',
      relocate: 'Yes',
      canWorkFromLocation: 'Yes',
      visaType: 'H-1B',
      salaryMin: '$120,000',
      salaryRange: '$120,000',
      workArrangement: 'Hybrid, On-site',
      fullName: 'Jordan Example',
      firstName: 'Jordan',
      lastName: 'Example',
      phone: '+1 555 555 0100',
      phoneDigits: '5555550100',
      phoneCountryCode: 'United States of America',
      email: 'jordan@example.com',
      city: 'Springfield',
      state: 'Illinois',
      country: 'United States',
      location: 'Springfield, Illinois',
      locatedInUS: 'Yes',
      linkedin: 'https://linkedin.example.org/in/jordan-example',
      portfolio: 'https://jordan.example.com',
      websiteUrl: 'https://linkedin.example.org/in/jordan-example',
      profileLinks: 'https://linkedin.example.org/in/jordan-example\nhttps://jordan.example.com',
      company: 'Acme Analytics',
      jobTitle: 'Data Analyst',
      workLocation: 'Springfield, IL',
      workStartDate: '10/2024',
      workStartMonth: 'October',
      workStartYear: '2024',
      currentRole: 'Yes',
      school: 'Example State University',
      degree: 'Master of Science',
      fieldOfStudy: 'Data Science',
      eduGradYear: '2024',
      graduationDate: '2024',
    });
    expect(map).not.toHaveProperty('zipCode');
    expect(map).not.toHaveProperty('preferredName');
    expect(map).not.toHaveProperty('salaryMax');
  });

  it('absent standard keys stay absent', () => {
    const map = buildTrackerFillMap(withStandard({}));
    for (const k of [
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
    ]) {
      expect(map, k).not.toHaveProperty(k);
    }
  });

  it('a false answer that is present becomes No', () => {
    const map = buildTrackerFillMap(
      withStandard({
        workAuthorization: false,
        sponsorshipNeeded: false,
        willingToRelocate: false,
        needsRelocationAssistance: false,
        willingToTravel: false,
      }),
    );
    expect(map).toMatchObject({
      workAuth: 'No',
      sponsorship: 'No',
      relocate: 'No',
      canWorkFromLocation: 'No',
      relocationAssistance: 'No',
      willingToTravel: 'No',
    });
  });

  it('start date comes from the notice period or the earliest start, never a default', () => {
    expect(buildTrackerFillMap(withStandard({ noticePeriod: '2 weeks' }))).toMatchObject({
      noticePeriod: '2 weeks',
      startDate: '2 weeks',
    });
    const dated = buildTrackerFillMap(
      withStandard({ earliestStartMonth: 3, earliestStartYear: 2027 }),
    );
    expect(dated.startDate).toBe('March 2027');
    expect(dated).not.toHaveProperty('noticePeriod');
  });

  it('salary range and clearance', () => {
    const map = buildTrackerFillMap(
      withStandard({ salaryMin: '150000', salaryMax: '190000', securityClearance: 'Secret' }),
    );
    expect(map).toMatchObject({
      salaryMin: '$150,000',
      salaryMax: '$190,000',
      salaryRange: '$150,000 - $190,000',
      securityClearance: 'Secret',
    });
  });

  it('an option label that is not a PURA label is dropped', () => {
    const map = buildTrackerFillMap(withStandard({ visaType: 'Martian', noticePeriod: 'Never' }));
    expect(map).not.toHaveProperty('visaType');
    expect(map).not.toHaveProperty('noticePeriod');
    expect(map).not.toHaveProperty('startDate');
  });

  it('identity keys need their source', () => {
    const map = buildTrackerFillMap(
      withProfile({
        city: '',
        country: '',
        phone: '',
        linkedin: undefined,
        portfolio: undefined,
        workExperience: [],
        education: undefined,
      }),
    );
    for (const k of [
      'location',
      'locatedInUS',
      'phoneCountryCode',
      'phoneDigits',
      'websiteUrl',
      'profileLinks',
      'company',
      'jobTitle',
      'currentRole',
      'workStartDate',
      'school',
      'degree',
      'graduationDate',
    ]) {
      expect(map, k).not.toHaveProperty(k);
    }
  });

  it('every key is in TRACKER_FILL_KEYS', () => {
    const full = withStandard({
      workAuthorization: true,
      sponsorshipNeeded: false,
      willingToRelocate: true,
      needsRelocationAssistance: true,
      willingToTravel: true,
      workArrangement: ['Remote'],
      salaryMin: '1',
      salaryMax: '2',
      earliestStartMonth: 1,
      earliestStartYear: 2027,
      noticePeriod: '1 month',
      visaType: 'H-1B',
      securityClearance: 'None',
    });
    for (const m of [MATCH, full]) {
      for (const k of Object.keys(buildTrackerFillMap(m))) expect(TRACKER_FILL_KEYS).toContain(k);
    }
  });

  it('ignores EEO and unknown keys smuggled into the match (defence in depth)', () => {
    const tainted = {
      ...MATCH,
      profile: { ...MATCH.profile, gender: 'Male', race: 'Asian', dateOfBirth: '1990-01-01' },
      answers: { ...MATCH.answers, standard: { ...MATCH.answers.standard, gender: 0 } },
    } as unknown as PacketMatch;
    const map = buildTrackerFillMap(tainted);
    for (const k of [...EEO_KEYS, 'isOver18', 'ageRange']) expect(map).not.toHaveProperty(k);
  });
});

describe('toMiraProfile', () => {
  it('maps labels to PURA option indices and sets skipEeo', () => {
    const p = toMiraProfile(
      withStandard({ visaType: 'OPT', noticePeriod: '2 weeks', securityClearance: 'TS/SCI' }),
    );
    expect(p.visaType).toBe(7);
    expect(p.noticePeriod).toBe(1);
    expect(p.securityClearance).toBe(4);
    expect(p.skipEeo).toBe(true);
    for (const k of ['gender', 'race', 'veteranStatus', 'disabilityStatus'] as const) {
      expect(p[k]).toBe(-1);
    }
    expect(p.dateOfBirth).toBe('');
    expect(p.answerBank).toEqual([]);
  });
});

describe('customToAnswerBank', () => {
  it('maps one-to-one', () => {
    expect(customToAnswerBank(MATCH.answers.custom)).toEqual([
      { question: 'are you open to working in-person', answer: 'Yes' },
    ]);
    const two = [
      { match: 'why this team', answer: 'A' },
      { match: 'earliest start', answer: 'B' },
    ];
    expect(customToAnswerBank(two)).toEqual([
      { question: 'why this team', answer: 'A' },
      { question: 'earliest start', answer: 'B' },
    ]);
  });

  it('ignores a match that normalizes to fewer than 3 characters (never match-everything)', () => {
    const bank = customToAnswerBank([
      { match: '', answer: 'x' },
      { match: '!!', answer: 'x' },
      { match: ' a b ', answer: 'x' },
      { match: '？？？', answer: 'x' },
      { match: '...', answer: 'x' },
      { match: 'why', answer: 'ok' },
    ]);
    expect(bank).toEqual([{ question: 'why', answer: 'ok' }]);
  });

  it('ignores EEO matches, including disguised ones', () => {
    const bank = customToAnswerBank(
      [
        'Gender identity',
        'ｇｅｎｄｅｒ',
        'g-e-n-d-e-r',
        'g e n d e r',
        'Race / ethnicity',
        'protected veteran',
        'Disability status',
        'sexual orientation',
        'your pronouns',
        'sex',
        'LGBTQ+ community',
        'are you hispanic',
      ]
        .map((match) => ({ match, answer: 'x' }))
        .concat([{ match: 'Essex office', answer: 'ok' }]),
    );
    expect(bank).toEqual([{ question: 'Essex office', answer: 'ok' }]);
  });

  it('drops entries with an empty answer', () => {
    expect(customToAnswerBank([{ match: 'why this team', answer: '' }])).toEqual([]);
  });
});

describe('resumeToFillValue', () => {
  it('builds PURA StoredFile JSON with a base64 data URL', () => {
    const bytes = new TextEncoder().encode('%PDF-1.4 test');
    expect(JSON.parse(resumeToFillValue(bytes, 'resume.pdf'))).toEqual({
      name: 'resume.pdf',
      type: 'application/pdf',
      data: 'data:application/pdf;base64,JVBERi0xLjQgdGVzdA==',
    });
  });

  it('encodes large inputs without overflowing the call stack', () => {
    const bytes = new Uint8Array(3_000_000).fill(65);
    const parsed = JSON.parse(resumeToFillValue(bytes, 'big.pdf')) as { data: string };
    expect(parsed.data.length).toBe('data:application/pdf;base64,'.length + 4_000_000);
  });
});

describe('work description (Workday Role Description)', () => {
  it('survives the tracker schema and reaches the PURA profile per job', async () => {
    const { matchSchema } = await import('../schemas');
    const jobs = [
      { ...MATCH.profile.workExperience![0]!, description: 'Ran the program.\nGoverned vendors.' },
      {
        company: 'Old Co',
        title: 'PM',
        location: 'Example City',
        startMonth: 5,
        startYear: 2020,
        current: false,
        endMonth: 8,
        endYear: 2022,
        description: 'Shipped the platform.',
      },
    ];
    const parsed = matchSchema.parse(withProfile({ workExperience: jobs })) as PacketMatch;
    const profile = toMiraProfile(parsed);
    expect(profile.workExperience.map((w) => w.description)).toEqual([
      'Ran the program.\nGoverned vendors.',
      'Shipped the platform.',
    ]);
    expect(profile.workExperience[1]).toMatchObject({ current: false, endMonth: 8, endYear: 2022 });
  });

  it('rejects a description over 2000 characters', async () => {
    const { matchSchema } = await import('../schemas');
    const job = { ...MATCH.profile.workExperience![0]!, description: 'x'.repeat(2001) };
    expect(matchSchema.safeParse(withProfile({ workExperience: [job] })).success).toBe(false);
  });
});

describe('phone device type and languages', () => {
  it('phoneDeviceType is filled only when the tracker says Mobile', () => {
    expect(buildTrackerFillMap(withProfile({ phoneDeviceType: 'Mobile' })).phoneDeviceType).toBe(
      'Mobile',
    );
    expect(buildTrackerFillMap(withProfile({ phoneDeviceType: 'Landline' }))).not.toHaveProperty(
      'phoneDeviceType',
    );
    expect(buildTrackerFillMap(MATCH)).not.toHaveProperty('phoneDeviceType');
  });

  it('languages survive the tracker schema and reach the PURA profile', async () => {
    const { matchSchema } = await import('../schemas');
    const languages = [
      { language: 'English', proficiency: 'Fluent' },
      { language: 'Spanish', proficiency: 'Native' },
    ] as const;
    const parsed = matchSchema.parse(
      withProfile({ phoneDeviceType: 'Mobile', languages: [...languages] }),
    ) as PacketMatch;
    expect(toMiraProfile(parsed).languages).toEqual(languages);
    expect(
      matchSchema.safeParse(
        withProfile({ languages: [{ language: 'English', proficiency: 'Great' }] } as never),
      ).success,
    ).toBe(false);
  });
});

describe('street address', () => {
  it('address1 and address2 survive the tracker schema and fill when present', async () => {
    const { matchSchema } = await import('../schemas');
    const parsed = matchSchema.parse(
      withProfile({ address1: '100 Example Street', address2: 'Apt 2' }),
    ) as PacketMatch;
    expect(parsed.profile.address1).toBe('100 Example Street');
    expect(toMiraProfile(parsed)).toMatchObject({
      address1: '100 Example Street',
      address2: 'Apt 2',
    });
    expect(buildTrackerFillMap(parsed)).toMatchObject({
      address1: '100 Example Street',
      address2: 'Apt 2',
    });
  });

  it('stays absent when the tracker sends no address', () => {
    const map = buildTrackerFillMap(MATCH);
    expect(map).not.toHaveProperty('address1');
    expect(map).not.toHaveProperty('address2');
    expect(
      buildTrackerFillMap(withProfile({ address1: '100 Example Street', address2: '' })),
    ).not.toHaveProperty('address2');
  });

  it('rejects an address line over 200 characters', async () => {
    const { matchSchema } = await import('../schemas');
    expect(matchSchema.safeParse(withProfile({ address1: 'x'.repeat(201) })).success).toBe(false);
  });
});
