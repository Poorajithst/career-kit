import type { FieldResult } from '@/lib/autofill/types';
import {
  MAX_CATEGORY,
  MAX_LABEL,
  MAX_REPORT_BYTES,
  MAX_REPORT_ITEMS,
  MAX_VALUE,
  TRUNCATED_LABEL,
  buildFillReport,
} from '../report';
import prefilledRequest from './fixtures/prefilled-request.json';

const URL_ = 'https://job-boards.greenhouse.io/example-research/jobs/1234500001';
const RESUME_BLOB = JSON.stringify({
  name: 'Jordan_Example_Resume.pdf',
  type: 'application/pdf',
  data: 'data:application/pdf;base64,JVBERi0xLjQgdGVzdA==',
});

let n = 0;
function log(partial: Partial<FieldResult>): FieldResult {
  n += 1;
  return {
    field: `Field ${n}`,
    value: '',
    status: 'skipped',
    elementHint: `input#f${n}`,
    ...partial,
  };
}

const bytes = (s: string) => new TextEncoder().encode(s).length;

describe('buildFillReport', () => {
  it('reproduces the contract §3.4 fixture', () => {
    const report = buildFillReport(
      [
        log({
          field: 'First Name',
          category: 'firstName',
          status: 'filled',
          value: 'Jordan',
          source: 'static-map',
        }),
        log({
          field: 'Resume/CV',
          category: 'resume',
          status: 'filled',
          widgetType: 'file-upload',
          value: 'Jordan_Example_Resume.pdf',
          source: 'static-map',
        }),
        log({
          field: 'Why Example Research Institute?',
          status: 'skipped',
          skipReason: 'no-value',
        }),
        log({ field: 'Gender', category: 'gender', status: 'skipped', skipReason: 'no-value' }),
      ],
      URL_,
    );
    expect(report).toEqual(prefilledRequest);
  });

  it('maps filled, unmatched and file names; excludes already-filled; truncates and caps', () => {
    const logs: FieldResult[] = [
      log({ field: 'Email', category: 'email', status: 'filled', value: 'a@b.c', source: 'ml' }),
      log({
        field: 'Resume',
        category: 'resume',
        status: 'filled',
        widgetType: 'file-upload',
        value: RESUME_BLOB,
      }),
      log({ field: 'Cover letter', status: 'filled', value: RESUME_BLOB }),
      log({ field: 'Phone', status: 'skipped', skipReason: 'already-filled' }),
      log({ field: 'Why us?', status: 'skipped', skipReason: 'no-value' }),
      log({ field: 'Upload', status: 'skipped', skipReason: 'wrong-type' }),
      log({ field: 'Text', status: 'skipped', skipReason: 'file-on-text' }),
      log({
        field: 'Country',
        category: 'country',
        status: 'failed',
        failReason: 'no-option-match',
      }),
      log({ field: 'Veteran', status: 'failed', failReason: 'no-dropdown' }),
      log({ field: 'X', status: 'failed', failReason: 'select-failed' }),
      log({ field: 'Y', status: 'failed' }),
      log({ field: 'L'.repeat(1000), status: 'filled', value: 'v'.repeat(5000) }),
    ];
    const r = buildFillReport(logs, URL_);
    expect(r.url).toBe(URL_);
    expect(r.filled).toEqual([
      { label: 'Email', category: 'email', value: 'a@b.c', source: 'ml' },
      {
        label: 'Resume',
        category: 'resume',
        value: 'Jordan_Example_Resume.pdf',
        source: null,
      },
      {
        label: 'Cover letter',
        category: null,
        value: 'Jordan_Example_Resume.pdf',
        source: null,
      },
      { label: 'L'.repeat(MAX_LABEL), category: null, value: 'v'.repeat(MAX_VALUE), source: null },
    ]);
    expect(r.unmatched).toEqual([
      { label: 'Why us?', category: null, reason: 'no-value' },
      { label: 'Upload', category: null, reason: 'wrong-type' },
      { label: 'Text', category: null, reason: 'file-on-text' },
      { label: 'Country', category: 'country', reason: 'no-option-match' },
      { label: 'Veteran', category: null, reason: 'no-dropdown' },
      { label: 'X', category: null, reason: 'select-failed' },
      { label: 'Y', category: null, reason: 'element-error' },
    ]);
    expect(JSON.stringify(r)).not.toContain('base64');
  });

  it('hidden fields are unmatched with reason hidden', () => {
    const r = buildFillReport(
      [log({ field: 'Race', category: 'race', status: 'skipped', skipReason: 'hidden' as never })],
      URL_,
    );
    expect(r.unmatched).toEqual([{ label: 'Race', category: 'race', reason: 'hidden' }]);
  });

  it('skips log entries that are not form fields (frame-policy notes, unknown reasons)', () => {
    const r = buildFillReport(
      [
        log({
          field: '(frame)',
          status: 'skipped',
          skipReason: 'form is in a third-party frame (https://x); not filled' as never,
        }),
        log({ field: 'No reason', status: 'skipped' }),
      ],
      URL_,
    );
    expect(r.unmatched).toEqual([]);
    expect(r.filled).toEqual([]);
  });

  it('dedupes like PURA (filled wins over skipped for the same element)', () => {
    const r = buildFillReport(
      [
        {
          field: 'City',
          value: '',
          status: 'skipped',
          skipReason: 'no-value',
          elementHint: 'input#c',
        },
        {
          field: 'City',
          value: 'Springfield',
          status: 'filled',
          source: 'rescan',
          elementHint: 'input#c',
        },
      ],
      URL_,
    );
    expect(r.filled).toEqual([
      { label: 'City', category: null, value: 'Springfield', source: 'rescan' },
    ]);
    expect(r.unmatched).toEqual([]);
  });

  it('strips control and bidi characters from page strings', () => {
    const r = buildFillReport(
      [
        log({
          field: 'Na\u0000me\u202e<script>\u0007\n\tx',
          category: 'first\u0000Name',
          status: 'filled',
          value: 'A\u0000B\u200f\r\nC',
        }),
        log({ field: '\u0000\u0001  \u2066', status: 'skipped', skipReason: 'no-value' }),
      ],
      URL_,
    );
    expect(r.filled[0]).toEqual({
      label: 'Name<script> x',
      category: 'firstName',
      value: 'AB C',
      source: null,
    });
    expect(r.unmatched[0]!.label).toBe('(no label)');
  });

  it('caps category length and drops an unknown source', () => {
    const r = buildFillReport(
      [log({ status: 'filled', value: 'v', category: 'c'.repeat(200), source: 'evil' as never })],
      URL_,
    );
    expect(r.filled[0]!.category).toHaveLength(MAX_CATEGORY);
    expect(r.filled[0]!.source).toBeNull();
  });

  it('caps the url at 2048 characters', () => {
    const r = buildFillReport([], `${URL_}?q=${'x'.repeat(5000)}`);
    expect(r.url.length).toBe(2048);
  });

  it('caps each list and keeps the body under the byte budget, with a truncation marker', () => {
    const big = '漢'.repeat(1000);
    const logs: FieldResult[] = [];
    for (let i = 0; i < 700; i++) {
      logs.push(
        log({ field: `${big}${i}`, status: 'filled', value: big, category: 'c'.repeat(60) }),
      );
      logs.push(log({ field: `${big}u${i}`, status: 'skipped', skipReason: 'no-value' }));
    }
    const r = buildFillReport(logs, URL_);
    expect(r.filled.length).toBeLessThanOrEqual(MAX_REPORT_ITEMS);
    expect(r.unmatched.length).toBeLessThanOrEqual(MAX_REPORT_ITEMS);
    expect(bytes(JSON.stringify(r))).toBeLessThanOrEqual(MAX_REPORT_BYTES);
    expect(MAX_REPORT_BYTES).toBeLessThanOrEqual(128 * 1024);
    const last = r.unmatched[r.unmatched.length - 1]!;
    expect(last.label).toBe(TRUNCATED_LABEL);
    expect(last.reason).toBe('no-value');
  });

  it('no truncation marker for a normal report', () => {
    const r = buildFillReport([log({ status: 'skipped', skipReason: 'no-value' })], URL_);
    expect(r.unmatched.map((u) => u.label)).not.toContain(TRUNCATED_LABEL);
  });
});
