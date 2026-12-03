import { clearChromeStore } from '@/test/chrome-mock';
import {
  TOKEN_KEY,
  clearTrackerToken,
  hasTrackerTokenEntry,
  loadTrackerToken,
  saveTrackerToken,
} from '../token';
import { enterServiceWorker, leaveServiceWorker } from './sw-context';

const GOOD = 'Ab9_-'.repeat(8) + 'xyz'; // 43 chars of the base64url alphabet

beforeEach(() => {
  clearChromeStore();
  enterServiceWorker();
});
afterEach(() => leaveServiceWorker());

describe('tracker token storage', () => {
  it('uses the contract storage key', () => {
    expect(TOKEN_KEY).toBe('mira_tracker_token');
  });

  it('save trims and stores; rejects short or odd tokens; clear removes', async () => {
    await saveTrackerToken(`  ${GOOD}\n`);
    expect(chrome.storage.local.set).toHaveBeenCalledWith({ [TOKEN_KEY]: GOOD });
    expect(await loadTrackerToken()).toBe(GOOD);

    for (const bad of [
      '',
      'a'.repeat(31),
      'a'.repeat(40) + ' b',
      'a'.repeat(40) + '=',
      'é'.repeat(40),
    ]) {
      await expect(saveTrackerToken(bad)).rejects.toThrow(/token/i);
    }
    expect(await loadTrackerToken()).toBe(GOOD);

    await clearTrackerToken();
    expect(await loadTrackerToken()).toBeNull();
  });

  it('rejects an over-long token', async () => {
    await expect(saveTrackerToken('a'.repeat(513))).rejects.toThrow(/token/i);
  });

  it('load returns null for a missing or tampered stored value', async () => {
    expect(await loadTrackerToken()).toBeNull();
    await chrome.storage.local.set({ [TOKEN_KEY]: 'short' });
    expect(await loadTrackerToken()).toBeNull();
    await chrome.storage.local.set({ [TOKEN_KEY]: { not: 'a string' } });
    expect(await loadTrackerToken()).toBeNull();
  });

  it('load refuses to run outside the service worker', async () => {
    await saveTrackerToken(GOOD);
    leaveServiceWorker();
    await expect(loadTrackerToken()).rejects.toThrow(/service worker/);
  });

  it('tracker mode stays on for a stored but tampered token (fail closed, no Mira fallback)', async () => {
    expect(await hasTrackerTokenEntry()).toBe(false);
    await chrome.storage.local.set({ [TOKEN_KEY]: 'short' });
    expect(await hasTrackerTokenEntry()).toBe(true);
    expect(await loadTrackerToken()).toBeNull();
    await saveTrackerToken(GOOD);
    expect(await hasTrackerTokenEntry()).toBe(true);
    await clearTrackerToken();
    expect(await hasTrackerTokenEntry()).toBe(false);
    leaveServiceWorker();
    await expect(hasTrackerTokenEntry()).rejects.toThrow(/service worker/);
  });
});
