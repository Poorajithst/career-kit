/**
 * Tracker token storage (contract §1 v1.1, §9). The token is the scoped
 * `me/.autofill_token`, kept in `chrome.storage.local` under TOKEN_KEY.
 *
 * Saving and clearing happen from the side-panel settings. Reading happens only
 * in the service worker: `loadTrackerToken` throws anywhere
 * else, and the network guard fails if TOKEN_KEY appears in a content-script
 * bundle. The token never goes into a message to a content script.
 */
import { assertServiceWorker } from './sw-only';

export const TOKEN_KEY = 'mira_tracker_token';

const TOKEN_PATTERN = /^[A-Za-z0-9_-]{32,512}$/;

export function isValidTrackerToken(value: unknown): value is string {
  return typeof value === 'string' && TOKEN_PATTERN.test(value);
}

export async function loadTrackerToken(): Promise<string | null> {
  assertServiceWorker('loadTrackerToken');
  const stored = await chrome.storage.local.get(TOKEN_KEY);
  const value: unknown = stored[TOKEN_KEY];
  return isValidTrackerToken(value) ? value : null;
}

/**
 * Tracker mode is on while ANY value sits under TOKEN_KEY, even one that fails the
 * token check, so a damaged token blocks fills instead of falling back to PURA's
 * stored profile (contract §9).
 */
export async function hasTrackerTokenEntry(): Promise<boolean> {
  assertServiceWorker('hasTrackerTokenEntry');
  const stored = await chrome.storage.local.get(TOKEN_KEY);
  const value: unknown = stored[TOKEN_KEY];
  return value !== undefined && value !== null && value !== '';
}

export async function saveTrackerToken(token: string): Promise<void> {
  const trimmed = token.trim();
  if (!isValidTrackerToken(trimmed)) {
    throw new Error(
      'That does not look like a tracker token (32+ letters, digits, "-" or "_"). Copy it again from me/.autofill_token.',
    );
  }
  await chrome.storage.local.set({ [TOKEN_KEY]: trimmed });
}

export async function clearTrackerToken(): Promise<void> {
  await chrome.storage.local.remove(TOKEN_KEY);
}
