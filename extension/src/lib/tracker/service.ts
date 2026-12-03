/**
 * Tracker side of the service worker: runtime messages from the side
 * panel, the tracker port, fills, the submit button and the confirmation-page hint.
 * `background.ts` only forwards to this module.
 *
 * Security: every TRACKER_* message and the tracker port are accepted
 * only from an extension page outside a tab; payloads are zod-checked; operations
 * are fixed. The token stays here and in the client; replies and pushes never
 * carry it.
 */
import type { TrackerClient } from './client';
import type { FillPhase, TrackerExecutor } from './execute';
import { LOST_REPLY_MESSAGE, failedExec } from './execute';
import {
  BLOCKED_MESSAGES,
  blocked,
  blockedFromError,
  lookupPacket,
  runTrackerFill,
  type BlockReason,
  type Blocked,
  type ExecResult,
  type LookupResult,
  type TrackerOutcome,
} from './fill';
import {
  TRACKER_PORT,
  isTrackerMessageType,
  trackerMessageSchema,
  type TrackerMessage,
} from './messages';
import { isExtensionPageSender } from './sender';
import { postingKey } from './posting-key';
import { looksSubmitted } from './submit-signal';
import type { TabRecord, TabStore } from './tab-state';
import type { Candidate, PacketSummary, TrackerError, UnmatchedItem } from './types';

export { TRACKER_PORT };

export const AMBIGUOUS_FILL_MESSAGE =
  'More than one packet matches this page. Pick one in the side panel; nothing was filled.';

export interface TrackerView {
  state: 'matched' | 'ambiguous' | 'blocked' | 'filled' | 'submitted';
  packet?: PacketSummary;
  candidates?: Candidate[];
  unmatched: UnmatchedItem[];
  reason?: BlockReason;
  message?: string;
  submitHint: boolean;
  reportSaved?: boolean;
  /** FILL was sent but the page never reported back. */
  replyLost?: boolean;
}

export type LookupReply = { mode: 'off' } | { mode: 'on'; tabId: number | null; view: TrackerView };
export interface SubmitReply {
  ok: boolean;
  message: string;
  applicationId?: number;
}
export interface TestReply {
  ok: boolean;
  tokenAccepted: boolean;
  message: string;
}

export interface TrackerServiceDeps {
  extensionBase: string;
  runtimeId: string;
  hasTokenEntry: () => Promise<boolean>;
  loadToken: () => Promise<string | null>;
  saveToken: (token: string) => Promise<void>;
  clearToken: () => Promise<void>;
  makeClient: (token: string) => TrackerClient;
  activeTab: () => Promise<chrome.tabs.Tab | undefined>;
  execute: TrackerExecutor;
  /** Upstream `runFillFromActiveTab` with a picked packet (busy flag, overlay, fill bar). */
  runFill: (packetId?: number) => Promise<unknown>;
  store: TabStore;
}

export interface TrackerService {
  isOn(): Promise<boolean>;
  fillTab(
    tab: Pick<chrome.tabs.Tab, 'id' | 'url'>,
    packetId?: number,
    onPhase?: (p: FillPhase) => void,
  ): Promise<ExecResult>;
  /** A reply promise for TRACKER_* messages, or null when the message is not ours. */
  handleMessage(message: unknown, sender: chrome.runtime.MessageSender): Promise<unknown> | null;
  /** True when the port is ours (accepted, or refused and disconnected). */
  connectPort(port: chrome.runtime.Port): boolean;
  onNavigation(details: { tabId: number; frameId: number; url: string }): Promise<void>;
  onTabRemoved(tabId: number): Promise<void>;
}

const blockedView = (b: Blocked): TrackerView => ({
  state: 'blocked',
  reason: b.reason,
  message: b.message,
  unmatched: [],
  submitHint: false,
});

const submittedText = (applicationId: number) =>
  `Logged as submitted (application #${applicationId}).`;

function recordView(packet: PacketSummary, record: TabRecord | null): TrackerView {
  if (!record || record.packet.id !== packet.id) {
    return { state: 'matched', packet, unmatched: [], submitHint: false };
  }
  const done = record.applicationId !== undefined;
  const view: TrackerView = {
    state: done ? 'submitted' : 'filled',
    packet,
    unmatched: record.unmatched,
    submitHint: record.submitHint,
    reportSaved: record.reportSaved,
  };
  if (record.replyLost) Object.assign(view, { replyLost: true, message: LOST_REPLY_MESSAGE });
  if (done) view.message = submittedText(record.applicationId!);
  return view;
}

/**
 * A tab's record applies only while the tab stays within the packet's
 * posting (same posting key as the filled page, or the packet's own match_key). Lever,
 * Greenhouse and Ashby host every employer on one origin, so the origin is not enough.
 */
function withinPosting(record: TabRecord, url: string): boolean {
  const key = postingKey(url);
  return key !== null && (key === record.packet.match_key || key === postingKey(record.pageUrl));
}

/**
 * After a fill, a page the tracker no longer matches to the packet (Lever
 * `/thanks`, Workday post-submit, a submitted packet's `no_open_packet`) or matches only
 * through a picker that names it (employer-hosted `gh_jid`) keeps the packet card and
 * the submit button from the tab's record. Only within the packet's posting.
 */
function recordFallback(
  r: LookupResult | TrackerOutcome,
  record: TabRecord | null,
): TrackerView | null {
  if (!record) return null;
  const names =
    r.kind === 'ambiguous' && r.candidates.some((c) => c.packet_id === record.packet.id);
  const gone = r.kind === 'blocked' && (r.reason === 'no-packet' || r.reason === 'no-open-packet');
  return names || gone ? recordView(record.packet, record) : null;
}

function outcomeView(outcome: TrackerOutcome): TrackerView {
  if (outcome.kind === 'blocked') return blockedView(outcome);
  if (outcome.kind === 'ambiguous') {
    return { state: 'ambiguous', candidates: outcome.candidates, unmatched: [], submitHint: false };
  }
  if (outcome.replyLost) {
    return {
      state: 'filled',
      packet: outcome.packet,
      unmatched: [],
      submitHint: false,
      reportSaved: outcome.reportSaved,
      replyLost: true,
      message: LOST_REPLY_MESSAGE,
    };
  }
  return {
    state: 'filled',
    packet: outcome.packet,
    unmatched: outcome.report.unmatched,
    submitHint: false,
    reportSaved: outcome.reportSaved,
    ...(outcome.reportSaved
      ? {}
      : { message: 'Filled, but the tracker did not save the fill report.' }),
  };
}

function submitError(err: TrackerError): string {
  if (err.kind === 'offline')
    return 'Tracker is not running at 127.0.0.1:5057; nothing was logged.';
  if (err.kind === 'unauthorized') return BLOCKED_MESSAGES.unauthorized;
  return `Not logged as submitted: ${err.message}`;
}

function testReply(res: Awaited<ReturnType<TrackerClient['getProfile']>>): TestReply {
  const notApproved = `Token accepted. ${BLOCKED_MESSAGES['profile-not-approved']}`;
  if (res.ok) {
    return res.data.approved
      ? { ok: true, tokenAccepted: true, message: 'Connected; profile approved' }
      : { ok: false, tokenAccepted: true, message: notApproved };
  }
  const b = blockedFromError(res);
  if (b.reason === 'profile-not-approved')
    return { ok: false, tokenAccepted: true, message: notApproved };
  return { ok: false, tokenAccepted: b.reason === 'profile-invalid', message: b.message };
}

export function createTrackerService(deps: TrackerServiceDeps): TrackerService {
  const ports = new Set<chrome.runtime.Port>();
  const views = new Map<number, TrackerView>();
  const inflight = new Map<number, Promise<SubmitReply>>();

  const push = (msg: Record<string, unknown>) => {
    for (const port of ports) {
      try {
        port.postMessage(msg);
      } catch {
        ports.delete(port);
      }
    }
  };
  const show = (tabId: number, view: TrackerView) => {
    views.set(tabId, view);
    push({ type: 'TRACKER_STATE', tabId, view });
  };

  async function lookup(): Promise<LookupReply> {
    if (!(await deps.hasTokenEntry())) return { mode: 'off' };
    const tab = await deps.activeTab();
    const tabId = tab?.id ?? null;
    const token = await deps.loadToken();
    if (!token) return { mode: 'on', tabId, view: blockedView(blocked('no-token')) };
    if (tab?.id === undefined || !tab.url) {
      return { mode: 'on', tabId, view: blockedView(blocked('no-packet')) };
    }
    const r = await lookupPacket(deps.makeClient(token), tab.url);
    if (r.kind === 'matched') {
      return { mode: 'on', tabId, view: recordView(r.packet, await deps.store.get(tab.id)) };
    }
    const fallback = recordFallback(r, await recordFor(tab.id, tab.url));
    return { mode: 'on', tabId, view: fallback ?? outcomeView(r) };
  }

  /** The tab's fill record, only while the tab is still within the packet's posting. */
  async function recordFor(tabId: number, url: string): Promise<TabRecord | null> {
    const record = await deps.store.get(tabId);
    return record && withinPosting(record, url) ? record : null;
  }

  async function runFor(
    token: string,
    target: { id: number; url: string },
    packetId: number | undefined,
    onPhase?: (p: FillPhase) => void,
  ): Promise<TrackerOutcome> {
    const run = (id: number | undefined) =>
      runTrackerFill({
        client: deps.makeClient(token),
        tabUrl: target.url,
        packetId: id,
        executeFill: (input, packet) =>
          deps.execute(
            input,
            { ...target, binding: { applyUrl: packet.apply_url, ats: packet.ats } },
            onPhase,
          ),
      });
    const outcome = await run(packetId);
    if (outcome.kind !== 'ambiguous' || packetId !== undefined) return outcome;
    // A picker that names the packet this tab was filled from re-uses it (gh_jid pages).
    const record = await recordFor(target.id, target.url);
    const known = record && outcome.candidates.some((c) => c.packet_id === record.packet.id);
    return known ? run(record.packet.id) : outcome;
  }

  async function remember(tabId: number, url: string, outcome: TrackerOutcome): Promise<void> {
    if (outcome.kind === 'filled') {
      const { packet, report, reportSaved } = outcome;
      await deps.store.set(tabId, {
        packet,
        pageUrl: url,
        unmatched: outcome.replyLost ? [] : report.unmatched,
        reportSaved,
        submitHint: false,
        ...(outcome.replyLost ? { replyLost: true } : {}),
      });
      return show(tabId, outcomeView(outcome));
    }
    const fallback = recordFallback(outcome, await recordFor(tabId, url));
    show(tabId, fallback ?? outcomeView(outcome));
  }

  async function fillTab(
    tab: Pick<chrome.tabs.Tab, 'id' | 'url'>,
    packetId?: number,
    onPhase?: (p: FillPhase) => void,
  ): Promise<ExecResult> {
    const tabId = tab.id;
    const url = tab.url ?? '';
    const token = await deps.loadToken();
    let outcome: TrackerOutcome;
    if (!token) outcome = blocked('no-token');
    else if (tabId === undefined || !url) outcome = blocked('no-packet');
    else outcome = await runFor(token, { id: tabId, url }, packetId, onPhase);
    if (tabId !== undefined) await remember(tabId, url, outcome);
    if (outcome.kind === 'filled') return outcome.exec;
    return failedExec(url, outcome.kind === 'ambiguous' ? AMBIGUOUS_FILL_MESSAGE : outcome.message);
  }

  async function doSubmit(packetId: number): Promise<SubmitReply> {
    const token = await deps.loadToken();
    if (!token) return { ok: false, message: BLOCKED_MESSAGES['no-token'] };
    const tab = await deps.activeTab();
    const res = await deps.makeClient(token).postSubmitted(packetId, tab?.url);
    if (!res.ok) return { ok: false, message: submitError(res) };
    const applicationId = res.data.application_id;
    const message = submittedText(applicationId);
    if (tab?.id !== undefined) {
      const record = await deps.store.get(tab.id);
      if (record && record.packet.id === packetId) {
        const next = { ...record, applicationId };
        await deps.store.set(tab.id, next);
        show(tab.id, recordView(record.packet, next));
      }
    }
    return { ok: true, message, applicationId };
  }

  /** One POST per packet at a time: a double click shares the first request. */
  function submit(packetId: number): Promise<SubmitReply> {
    const running = inflight.get(packetId);
    if (running) return running;
    const p = doSubmit(packetId).finally(() => inflight.delete(packetId));
    inflight.set(packetId, p);
    return p;
  }

  async function test(): Promise<TestReply> {
    const token = await deps.loadToken();
    if (!token) return { ok: false, tokenAccepted: false, message: BLOCKED_MESSAGES['no-token'] };
    return testReply(await deps.makeClient(token).getProfile());
  }

  async function setToken(token: string): Promise<{ ok: boolean; message?: string }> {
    try {
      await deps.saveToken(token);
    } catch (e) {
      const text = e instanceof Error ? e.message : '';
      const safe = text && !(token.trim() && text.includes(token.trim()));
      return { ok: false, message: safe ? text : 'Could not save the token.' };
    }
    push({ type: 'TRACKER_MODE', mode: 'on' });
    return { ok: true };
  }

  async function clearToken(): Promise<{ ok: true }> {
    await deps.clearToken();
    await deps.store.clear();
    views.clear();
    push({ type: 'TRACKER_MODE', mode: 'off' });
    return { ok: true };
  }

  async function pick(packetId: number): Promise<LookupReply> {
    const tab = await deps.activeTab();
    await deps.runFill(packetId);
    const view = tab?.id !== undefined ? views.get(tab.id) : undefined;
    return view ? { mode: 'on', tabId: tab!.id!, view } : lookup();
  }

  function dispatch(m: TrackerMessage): Promise<unknown> {
    switch (m.type) {
      case 'TRACKER_MODE':
        return deps.hasTokenEntry().then((on) => ({ mode: on ? 'on' : 'off' }));
      case 'TRACKER_LOOKUP':
        return lookup();
      case 'TRACKER_PICK':
        return pick(m.packetId);
      case 'TRACKER_SUBMITTED':
        return submit(m.packetId);
      case 'TRACKER_TEST':
        return test();
      case 'TRACKER_TOKEN_SET':
        return setToken(m.token);
      case 'TRACKER_TOKEN_CLEAR':
        return clearToken();
    }
  }

  return {
    isOn: () => deps.hasTokenEntry(),
    fillTab,
    handleMessage(message, sender) {
      if (!isTrackerMessageType(message)) return null;
      if (!isExtensionPageSender(sender, deps.extensionBase, deps.runtimeId)) {
        return Promise.resolve({ ok: false, error: 'forbidden' });
      }
      const parsed = trackerMessageSchema.safeParse(message);
      if (!parsed.success) return Promise.resolve({ ok: false, error: 'invalid message' });
      return dispatch(parsed.data).catch(() => ({ ok: false, error: 'failed' }));
    },
    connectPort(port) {
      if (port.name !== TRACKER_PORT) return false;
      if (!isExtensionPageSender(port.sender, deps.extensionBase, deps.runtimeId)) {
        port.disconnect();
        return true;
      }
      ports.add(port);
      port.onDisconnect.addListener(() => ports.delete(port));
      return true;
    },
    async onNavigation({ tabId, url }) {
      // The hint is for the packet's posting only, never another job's page.
      const record = await deps.store.get(tabId);
      if (!record || !looksSubmitted(url) || !withinPosting(record, url)) return;
      const next = { ...record, submitHint: true };
      await deps.store.set(tabId, next);
      views.set(tabId, recordView(record.packet, next));
      push({ type: 'TRACKER_SUBMIT_HINT', tabId });
    },
    async onTabRemoved(tabId) {
      views.delete(tabId);
      await deps.store.remove(tabId);
    },
  };
}
