/**
 * The tracker service bound to the real service-worker APIs.
 * `background.ts` creates it once and forwards messages, ports and navigation
 * events to it.
 */
import type { Settings } from '@/lib/settings';
import { createTrackerClient } from './client';
import { createTrackerExecutor } from './execute';
import { createTrackerService, type TrackerService } from './service';
import { sessionTabStore } from './tab-state';
import {
  clearTrackerToken,
  hasTrackerTokenEntry,
  loadTrackerToken,
  saveTrackerToken,
} from './token';

export function createWorkerTrackerService(deps: {
  ensureOffscreen: () => Promise<void>;
  loadSettings: () => Promise<Settings>;
  runFill: (packetId?: number) => Promise<unknown>;
}): TrackerService {
  return createTrackerService({
    extensionBase: chrome.runtime.getURL(''),
    runtimeId: chrome.runtime.id,
    hasTokenEntry: hasTrackerTokenEntry,
    loadToken: loadTrackerToken,
    saveToken: saveTrackerToken,
    clearToken: clearTrackerToken,
    makeClient: (token) => createTrackerClient(token),
    activeTab: async () => (await chrome.tabs.query({ active: true, currentWindow: true }))[0],
    execute: createTrackerExecutor({
      ensureOffscreen: deps.ensureOffscreen,
      loadSettings: deps.loadSettings,
    }),
    runFill: deps.runFill,
    store: sessionTabStore(),
  });
}
