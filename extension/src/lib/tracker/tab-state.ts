/**
 * Per-tab tracker state in `chrome.storage.session`: which packet a
 * tab was filled from, what was left for the user, and whether the URL looked
 * like a confirmation page. Session storage is not readable by content scripts
 * (default TRUSTED_CONTEXTS access) and is gone when the browser closes.
 */
import type { StopReason } from './auto-submit';
import type { Automation, FillSource, PacketSummary, UnmatchedItem } from './types';

export const TRACKER_TABS_KEY = 'mira_tracker_tabs';

export type AutoState = 'running' | 'stopped' | 'clicked' | 'logged';

export interface TabRecord {
  packet: PacketSummary;
  /** The URL the fill ran on; the record only applies within the same posting. */
  pageUrl: string;
  unmatched: UnmatchedItem[];
  reportSaved: boolean;
  submitHint: boolean;
  applicationId?: number;
  /** FILL was sent but the page never reported back. */
  replyLost?: boolean;
  /** The frame and document FILL was delivered to; SUBMIT_CHECK / SUBMIT_PRESS go there only. */
  frame?: { frameId: number; documentId: string };
  /** When the fill finished (ms since the epoch). */
  filledAt?: number;
  /** The match's `automation` block at fill time. */
  automation?: Automation;
  /** The last report's filled items, never their values. */
  filled?: Array<{ label: string; category: string | null; source: FillSource | null }>;
  /** The fill was started from the side panel (fill button or packet pick), D3. */
  fromPanel?: boolean;
  /**
   * The auto-submit run for this fill, persisted from its start (R13): `running` while it
   * checks and claims, `clicked` before Submit is pressed, then `stopped` or `logged`.
   */
  auto?: {
    state: AutoState;
    stop?: StopReason;
    message: string;
    clickedAt?: number;
  };
}

export interface TabStore {
  get(tabId: number): Promise<TabRecord | null>;
  set(tabId: number, record: TabRecord): Promise<void>;
  remove(tabId: number): Promise<void>;
  clear(): Promise<void>;
}

interface Area {
  get(key: string): Promise<Record<string, unknown>>;
  set(items: Record<string, unknown>): Promise<void>;
  remove(key: string): Promise<void>;
}

type Records = Record<string, TabRecord>;

export function sessionTabStore(area: Area = chrome.storage.session): TabStore {
  const read = async (): Promise<Records> => {
    const raw = (await area.get(TRACKER_TABS_KEY))[TRACKER_TABS_KEY];
    return raw && typeof raw === 'object' && !Array.isArray(raw) ? { ...(raw as Records) } : {};
  };
  const write = (records: Records) => area.set({ [TRACKER_TABS_KEY]: records });
  return {
    async get(tabId) {
      return (await read())[String(tabId)] ?? null;
    },
    async set(tabId, record) {
      await write({ ...(await read()), [String(tabId)]: record });
    },
    async remove(tabId) {
      const { [String(tabId)]: _gone, ...rest } = await read();
      await write(rest);
    },
    clear: () => area.remove(TRACKER_TABS_KEY),
  };
}
