import { postingKey, samePosting } from '../posting-key';

describe('postingKey: contract §6 worked examples', () => {
  it.each([
    ['https://job-boards.greenhouse.io/example-research/jobs/1234500001', 'greenhouse/1234500001'],
    [
      'https://boards.greenhouse.io/example-research/jobs/1234500001?gh_src=abc#app',
      'greenhouse/1234500001',
    ],
    ['https://www.example.test/careers/jobs?gh_jid=1234500001', 'greenhouse/1234500001'],
    [
      'https://boards.greenhouse.io/embed/job_app?for=example-research&token=1234500001',
      'greenhouse/1234500001',
    ],
    [
      'https://jobs.ashbyhq.com/acme/0a1b2c3d-1111-4222-8333-444455556666/application',
      'ashby/0a1b2c3d-1111-4222-8333-444455556666',
    ],
    [
      'https://jobs.ashbyhq.com/acme/7e8f9a0b-5555-4666-8777-888899990000',
      'ashby/7e8f9a0b-5555-4666-8777-888899990000',
    ],
    [
      'https://acme.example.test/careers/x?ashby_jid=0a1b2c3d-1111-4222-8333-444455556666',
      'ashby/0a1b2c3d-1111-4222-8333-444455556666',
    ],
    [
      'https://example.wd1.myworkdayjobs.com/External_Career_Site/job/Springfield/Senior-Data-Analyst_26-0001',
      'example.wd1.myworkdayjobs.com/_26-0001',
    ],
    [
      'https://example.wd1.myworkdayjobs.com/en-US/External_Career_Site/job/Springfield/Senior-Data-Analyst_26-0001/apply/applyManually',
      'example.wd1.myworkdayjobs.com/_26-0001',
    ],
    [
      'https://jobs.lever.co/acme/0b3e4c1a-1111-2222-3333-444455556666/apply?lever-source=LinkedIn',
      'jobs.lever.co/acme/0b3e4c1a-1111-2222-3333-444455556666',
    ],
    [
      'https://careers-acme.icims.com/jobs/12345/data-analyst/job?in_iframe=1',
      'careers-acme.icims.com/jobs/12345',
    ],
    [
      'https://careers-acme.icims.com/jobs/12345/data-analyst/login',
      'careers-acme.icims.com/jobs/12345',
    ],
    ['https://www.amazon.jobs/en/jobs/1234500013', 'amazon.jobs/jobs/1234500013'],
    [
      'https://apply.careers.microsoft.com/careers/job/1234500014',
      'apply.careers.microsoft.com/job/1234500014',
    ],
    [
      'https://www.google.com/about/careers/applications/jobs/results/1234500015-data-analyst/',
      'google.com/about/careers/applications/jobs/results/1234500015-data-analyst',
    ],
    ['HTTPS://Jobs.Lever.co/Acme/abc/', 'jobs.lever.co/acme/abc'],
  ])('%s → %s', (url, key) => {
    expect(postingKey(url)).toBe(key);
  });

  it('non-http and unparsable URLs have no key', () => {
    expect(postingKey('ftp://example.com/x')).toBeNull();
    expect(postingKey('not a url')).toBeNull();
  });
});

describe('postingKey: post-submit pages stay within their posting', () => {
  it.each([
    [
      'https://jobs.lever.co/acme/0b3e4c1a-1111-2222-3333-444455556666/thanks',
      'jobs.lever.co/acme/0b3e4c1a-1111-2222-3333-444455556666',
    ],
    [
      'https://job-boards.greenhouse.io/example-research/jobs/1234500001/confirmation',
      'greenhouse/1234500001',
    ],
    [
      'https://example.wd1.myworkdayjobs.com/en-US/External_Career_Site/job/Springfield/Senior-Data-Analyst_26-0001/apply/thank-you',
      'example.wd1.myworkdayjobs.com/_26-0001',
    ],
  ])('%s → %s', (url, key) => {
    expect(postingKey(url)).toBe(key);
  });

  it('samePosting: same posting yes; another employer on the same ATS host no', () => {
    const acme = 'https://jobs.lever.co/acme/0b3e4c1a-1111-2222-3333-444455556666/apply';
    expect(
      samePosting(acme, 'https://jobs.lever.co/acme/0b3e4c1a-1111-2222-3333-444455556666/thanks'),
    ).toBe(true);
    expect(
      samePosting(
        acme,
        'https://jobs.lever.co/betacorp/9f9f9f9f-1111-2222-3333-444455556666/thanks',
      ),
    ).toBe(false);
    expect(
      samePosting(
        'https://job-boards.greenhouse.io/example-research/jobs/1234500001',
        'https://job-boards.greenhouse.io/otherco/jobs/123/confirmation',
      ),
    ).toBe(false);
    expect(samePosting('ftp://x/y', 'ftp://x/y')).toBe(false);
  });
});
