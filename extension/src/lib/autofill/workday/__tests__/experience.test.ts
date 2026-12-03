import { describe, it, expect, vi, beforeEach } from 'vitest';

// The MAIN-world bridge is unavailable in tests: set the value directly, as the page script would.
vi.mock('../../bridge', () => ({
  bridgeSetText: vi.fn(async (el: HTMLInputElement | HTMLTextAreaElement, value: string) => {
    el.value = value;
    return true;
  }),
}));
vi.mock('../../fillers/workday', () => ({
  fillWorkdayDropdown: vi.fn(async () => ({ status: 'filled' })),
  fillWorkdayDate: vi.fn(async () => ({ status: 'filled' })),
  fillWorkdayMultiselect: vi.fn(async () => ({ status: 'filled' })),
}));

import { prepareAndFillWorkdayExperience } from '../experience';
import { fillWorkdayDropdown } from '../../fillers/workday';
import type { Profile } from '../../../schema';

/** A Workday "My Experience" page whose Work Experience "Add" button appends one block per click. */
function buildPage(): void {
  document.body.innerHTML = `
    <div data-automation-id="applyFlowMyExpPage">
      <div role="group" id="work-group">
        <h3 id="Work-Experience-section">Work Experience</h3>
        <div id="work-panels"></div>
        <button data-automation-id="add-button">Add</button>
      </div>
    </div>`;
  let n = 0;
  document.querySelector('[data-automation-id="add-button"]')!.addEventListener('click', () => {
    n += 1;
    const panel = document.createElement('div');
    panel.setAttribute('role', 'group');
    panel.setAttribute('aria-labelledby', `Work-Experience-${n}-panel`);
    panel.innerHTML = `
      <div data-automation-id="formField-jobTitle"><label>Job Title*</label><input type="text"></div>
      <div data-automation-id="formField-companyName"><label>Company*</label><input type="text"></div>
      <div data-automation-id="formField-roleDescription"><label>Role Description*</label><textarea></textarea></div>`;
    document.getElementById('work-panels')!.appendChild(panel);
  });
}

const profile = (
  jobs: Array<{ title: string; company: string; description: string }>,
  languages: Array<{ language: string; proficiency: string }> = [],
): Profile =>
  ({
    workExperience: jobs.map((j) => ({ ...j, location: '', current: false })),
    education: [],
    languages,
    linkedin: '',
    github: '',
    portfolio: '',
  }) as unknown as Profile;

/**
 * A Workday "Languages" section: each Add appends Language*, "I am fluent" and one dropdown per level label
 * (default a single Level*; some tenants show Reading*, Speaking*, Writing*).
 */
function addLanguagesSection(levelLabels: string[] = ['Level*']): void {
  const page = document.querySelector('[data-automation-id="applyFlowMyExpPage"]')!;
  const group = document.createElement('div');
  group.setAttribute('role', 'group');
  group.innerHTML = `
    <h3 id="Languages-section">Languages</h3>
    <div id="lang-panels"></div>
    <button data-automation-id="add-button">Add</button>`;
  page.appendChild(group);
  let n = 0;
  group.querySelector('[data-automation-id="add-button"]')!.addEventListener('click', () => {
    n += 1;
    const panel = document.createElement('div');
    panel.setAttribute('role', 'group');
    panel.setAttribute('aria-labelledby', `Languages-${n}-panel`);
    panel.innerHTML = `
      <div data-automation-id="formField-language"><label>Language*</label>
        <button aria-haspopup="listbox">Select One</button></div>
      <div data-automation-id="formField-native"><label>I am fluent in this language.</label>
        <input type="checkbox"></div>
      ${levelLabels
        .map(
          (
            l,
            i,
          ) => `<div data-automation-id="formField-languageProficiency-${i}"><label>${l}</label>
        <button aria-haspopup="listbox">Select One</button></div>`,
        )
        .join('')}`;
    group.querySelector('#lang-panels')!.appendChild(panel);
  });
}

describe('Workday experience: Role Description and Languages', () => {
  beforeEach(buildPage);

  it('fills each block’s Role Description textarea from its own job', async () => {
    const logs = await prepareAndFillWorkdayExperience(
      profile([
        { title: 'PM', company: 'A Co', description: 'Did A.' },
        { title: 'Analyst', company: 'B Co', description: 'Did B.' },
      ]),
    );
    const areas = [...document.querySelectorAll('textarea')].map((t) => t.value);
    expect(areas).toEqual(['Did A.', 'Did B.']);
    expect(logs.filter((l) => l.field === 'Role Description*').map((l) => l.value)).toEqual([
      'Did A.',
      'Did B.',
    ]);
  }, 15_000);

  it('fills one Languages block per language: language, fluent box and level', async () => {
    addLanguagesSection();
    vi.mocked(fillWorkdayDropdown).mockClear();
    const logs = await prepareAndFillWorkdayExperience(
      profile(
        [],
        [
          { language: 'English', proficiency: 'Fluent' },
          { language: 'French', proficiency: 'Native' },
        ],
      ),
    );
    const calls = vi.mocked(fillWorkdayDropdown).mock.calls.map((c) => [c[1], c[2]]);
    expect(calls).toEqual([
      ['English', 'language'],
      ['Fluent', 'languageLevel'],
      ['French', 'language'],
      ['Native', 'languageLevel'],
    ]);
    const boxes = [...document.querySelectorAll<HTMLInputElement>('#lang-panels input')];
    expect(boxes.map((b) => b.checked)).toEqual([true, true]);
    expect(logs.filter((l) => l.field === 'Language*').map((l) => l.value)).toEqual([
      'English',
      'French',
    ]);
  }, 15_000);

  it('leaves the fluent box clear below Fluent', async () => {
    addLanguagesSection();
    await prepareAndFillWorkdayExperience(
      profile([], [{ language: 'Spanish', proficiency: 'Basic' }]),
    );
    expect(document.querySelector<HTMLInputElement>('#lang-panels input')!.checked).toBe(false);
  }, 15_000);

  it('fills every per-skill level dropdown: Reading, Speaking, Writing, Comprehension, Overall', async () => {
    addLanguagesSection(['Reading*', 'Speaking*', 'Writing*', 'Comprehension*', 'Overall*']);
    vi.mocked(fillWorkdayDropdown).mockClear();
    await prepareAndFillWorkdayExperience(
      profile([], [{ language: 'English', proficiency: 'Fluent' }]),
    );
    const calls = vi.mocked(fillWorkdayDropdown).mock.calls.map((c) => [c[1], c[2]]);
    expect(calls).toEqual([
      ['English', 'language'],
      ...Array.from({ length: 5 }, () => ['Fluent', 'languageLevel']),
    ]);
  }, 15_000);
});
