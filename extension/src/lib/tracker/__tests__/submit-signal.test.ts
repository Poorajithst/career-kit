import { looksSubmitted } from '../submit-signal';

describe('looksSubmitted (highlight only, contract §9)', () => {
  it.each([
    'https://job-boards.greenhouse.io/example-research/jobs/1234500001/confirmation',
    'https://x.myworkdayjobs.com/site/job/a/b_1/apply/thank-you',
    'https://jobs.lever.co/acme/abc/thanks',
    'https://jobs.ashbyhq.com/acme/abc/application?submitted=1',
    'https://jobs.example.com/apply/Application_Received',
    'https://jobs.example.com/apply/THANKYOU',
    'https://jobs.example.com/apply/thank_you',
    'https://jobs.example.com/apply/done?state=success',
  ])('true for %s', (url) => {
    expect(looksSubmitted(url)).toBe(true);
  });

  it.each([
    // contract §6 rows 1, 5, 9
    'https://job-boards.greenhouse.io/example-research/jobs/1234500001',
    'https://jobs.ashbyhq.com/acme/0a1b2c3d-1111-4222-8333-444455556666/application',
    'https://example.wd1.myworkdayjobs.com/en-US/External_Career_Site/job/Springfield/Senior-Data-Analyst_26-0001/apply/applyManually',
    // host and fragment do not count
    'https://success.example.com/jobs/1',
    'https://jobs.example.com/jobs/1#thank-you',
    'not a url',
    'chrome://extensions',
  ])('false for %s', (url) => {
    expect(looksSubmitted(url)).toBe(false);
  });
});
