/**
 * Tracker side of the service worker: runtime messages from the side
 * panel, the tracker port, fills, the submit button, the confirmation-page hint and
 * the auto-submit run (contract §9 "Auto-submit (kit-1.4)").
 * `background.ts` only forwards to this module.
 *
 * Security: every TRACKER_* message and the tracker port are accepted
 * only from an extension page outside a tab; payloads are zod-checked; operations
 * are fixed. The token stays here and in the client; replies and pushes never
 * carry it.
 */
import type { z } from 'zod';
import type { PageCheck } from '@/lib/submit/page-check';
import {
  AUTO_SUBMIT_DELAY_MS,
  CONFIRM_WINDOW_MS,
  MAX_FILL_AGE_MS,
  STOP_MESSAGES,
  UNREADABLE_PAGE,
  decide,
  pageCheckSchema,
  pressReplySchema,
  type StopReason,
} from './auto-submit';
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
import type { AutoState, TabRecord, TabStore } from './tab-state';
import type { Candidate, PacketSummary, TrackerError, UnmatchedItem } from './types';

export { TRACKER_PORT };

export const AMBIGUOUS_FILL_MESSAGE =
  'Pick the packet for this page in the side panel; nothing was filled.';

export interface TrackerView {
  state: 'matched' | 'ambiguous' | 'blocked' | 'filled' | 'submitted';
  packet?: PacketSummary;
  candidates?: Candidate[];
  unmatched: UnmatchedItem[];
  /** Labels of fields filled from the on-device classifier's guess, for the user to check (F3). */
  guessed?: string[];
  reason?: BlockReason;
  message?: string;
  submitHint: boolean;
  reportSaved?: boolean;
  /** FILL was sent but the page never reported back. */
  replyLost?: boolean;
  /** Auto-submit for a fill from the tab's record: the countdown, or how the run ended. */
  auto?: {
    eligible: boolean;
    delayMs: number;
    state?: AutoState;
    message?: string;
  };
}

export type LookupReply = { mode: 'off' } | { mode: 'on'; tabId: number | null; view: TrackerView };
export interface SubmitReply {
  ok: boolean;
  message: string;
  applicationId?: number;
}
/** TRACKER_AUTO_SUBMIT / TRACKER_AUTO_CANCEL reply; `view` is also pushed on the port. */
export interface AutoReply {
  ok: boolean;
  view?: TrackerView;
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
  /** Clock for fill age and the confirmation window (default `Date.now`). */
  now?: () => number;
}

/** How a fill was started; only a side-panel fill may count down to an auto-submit (D3). */
export interface FillOptions {
  fromPanel?: boolean;
}

export interface TrackerService {
  isOn(): Promise<boolean>;
  fillTab(
    tab: Pick<chrome.tabs.Tab, 'id' | 'url'>,
    packetId?: number,
    onPhase?: (p: FillPhase) => void,
    options?: FillOptions,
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

const RUNNING = { state: 'running' as const, message: 'PURA is checking the page…' };
const MAY_HAVE_PRESSED = 'PURA may have pressed Submit. Waiting for the confirmation page…';
/** A `clicked` run with no confirmation page after CONFIRM_WINDOW_MS (D5): the user decides. */
export const NO_CONFIRMATION_MESSAGE =
  "No confirmation page within 30 s. Check the employer's site; if the application went through, press I submitted this.";
const loggedText = (applicationId: number) =>
  `PURA submitted this application and logged it (application #${applicationId}).`;

/**
 * The countdown is offered for a fresh, saved, side-panel fill the tracker called
 * eligible, until a run starts; after that the view carries how the run ended.
 */
function autoView(record: TabRecord, now: number): NonNullable<TrackerView['auto']> {
  const delayMs = AUTO_SUBMIT_DELAY_MS;
  const run = record.auto;
  if (run) {
    const late =
      run.state === 'clicked' &&
      run.clickedAt !== undefined &&
      now - run.clickedAt > CONFIRM_WINDOW_MS;
    return {
      eligible: false,
      delayMs,
      state: run.state,
      message: late ? NO_CONFIRMATION_MESSAGE : run.message,
    };
  }
  const fresh = record.filledAt !== undefined && now - record.filledAt <= MAX_FILL_AGE_MS;
  const eligible =
    record.fromPanel === true &&
    record.automation?.eligible === true &&
    record.reportSaved &&
    !record.replyLost &&
    record.applicationId === undefined &&
    fresh;
  return { eligible, delayMs };
}

/** Labels (never values) of fills whose field the on-device classifier guessed; each label once. */
function guessedLabels(
  items: ReadonlyArray<{ label: string; source: string | null }> = [],
): string[] {
  return [...new Set(items.filter((f) => f.source === 'ml').map((f) => f.label))];
}

function recordView(packet: PacketSummary, record: TabRecord | null, now: number): TrackerView {
  if (!record || record.packet.id !== packet.id) {
    return { state: 'matched', packet, unmatched: [], submitHint: false };
  }
  const done = record.applicationId !== undefined;
  const view: TrackerView = {
    state: done ? 'submitted' : 'filled',
    packet,
    unmatched: record.unmatched,
    guessed: record.replyLost ? [] : guessedLabels(record.filled),
    submitHint: record.submitHint,
    reportSaved: record.reportSaved,
    auto: autoView(record, now),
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
  now: number,
): TrackerView | null {
  if (!record) return null;
  const names =
    r.kind === 'ambiguous' && r.candidates.some((c) => c.packet_id === record.packet.id);
  const gone = r.kind === 'blocked' && (r.reason === 'no-packet' || r.reason === 'no-open-packet');
  return names || gone ? recordView(record.packet, record, now) : null;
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
      guessed: [],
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
    guessed: guessedLabels(outcome.report.filled),
    submitHint: false,
    reportSaved: outcome.reportSaved,
    ...(outcome.reportSaved
      ? {}
      : { message: 'Filled, but the tracker did not save the fill report.' }),
  };
}

/** A refused claim (contract §3.6) → the stop the panel shows. */
function claimStop(err: TrackerError): StopReason {
  switch (err.code) {
    case 'daily_cap':
      return 'cap';
    case 'not_approved':
      return 'not-approved';
    case 'auto_submit_off':
      return 'off';
    default:
      return 'tracker';
  }
}

type Frame = NonNullable<TabRecord['frame']>;

/** The frame's documentId now, or null when the frame is gone. */
async function frameDocumentId(tabId: number, frameId: number): Promise<string | null> {
  const frame = await chrome.webNavigation.getFrame({ tabId, frameId }).catch(() => null);
  return frame?.documentId ?? null;
}

/**
 * A message to the filled frame and document only: the content script runs in every
 * frame, so a send without `frameId` would reach them all. A send error or a reply of
 * the wrong shape is null.
 */
async function sendToFrame<T>(
  tabId: number,
  frame: Frame,
  message: { type: string },
  schema: z.ZodType<T>,
): Promise<T | null> {
  try {
    const reply: unknown = await chrome.tabs.sendMessage(tabId, message, {
      frameId: frame.frameId,
      documentId: frame.documentId,
    });
    const parsed = schema.safeParse(reply);
    return parsed.success ? parsed.data : null;
  } catch {
    return null;
  }
}

/** The documentId and SUBMIT_CHECK report of the filled frame, if it still shows that document. */
async function inspectFrame(
  tabId: number,
  frame: Frame | undefined,
): Promise<{ documentId: string | null; check: PageCheck }> {
  const documentId = frame ? await frameDocumentId(tabId, frame.frameId) : null;
  if (!frame || documentId !== frame.documentId) return { documentId, check: UNREADABLE_PAGE };
  const check = await sendToFrame(tabId, frame, { type: 'SUBMIT_CHECK' }, pageCheckSchema);
  return check ? { documentId, check } : { documentId: null, check: UNREADABLE_PAGE };
}

/** Same fill (packet and fill time) as `record`. */
const sameFill = (a: TabRecord | null, record: TabRecord): a is TabRecord =>
  !!a && a.packet.id === record.packet.id && a.filledAt === record.filledAt;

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
  const autoInflight = new Map<number, Promise<AutoReply>>();
  const now = deps.now ?? Date.now;
  const tabLocks = new Map<number, Promise<unknown>>();

  /**
   * Read-modify-write of a tab's record, one at a time per tab, so a write never
   * starts from a stale read (R13). `change` returns null to write nothing.
   */
  function update(
    tabId: number,
    change: (current: TabRecord | null) => TabRecord | null,
  ): Promise<TabRecord | null> {
    const run = (tabLocks.get(tabId) ?? Promise.resolve())
      .catch(() => undefined)
      .then(async () => {
        const next = change(await deps.store.get(tabId));
        if (next) await deps.store.set(tabId, next);
        return next;
      });
    tabLocks.set(tabId, run);
    const release = () => {
      if (tabLocks.get(tabId) === run) tabLocks.delete(tabId);
    };
    run.then(release, release);
    return run;
  }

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
      return {
        mode: 'on',
        tabId,
        view: recordView(r.packet, await deps.store.get(tab.id), now()),
      };
    }
    const fallback = recordFallback(r, await recordFor(tab.id, tab.url), now());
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

  async function remember(
    tabId: number,
    url: string,
    outcome: TrackerOutcome,
    fromPanel: boolean,
  ): Promise<void> {
    if (outcome.kind === 'filled') {
      const { packet, report, reportSaved, automation, exec } = outcome;
      const record: TabRecord = {
        packet,
        pageUrl: url,
        unmatched: outcome.replyLost ? [] : report.unmatched,
        reportSaved,
        submitHint: false,
        ...(outcome.replyLost ? { replyLost: true } : {}),
        ...(exec.frame ? { frame: exec.frame } : {}),
        filledAt: now(),
        automation,
        // Labels, categories and sources only: never the filled values.
        filled: report.filled.map(({ label, category, source }) => ({ label, category, source })),
        ...(fromPanel ? { fromPanel: true } : {}),
      };
      await update(tabId, () => record);
      return show(tabId, { ...outcomeView(outcome), auto: autoView(record, now()) });
    }
    const fallback = recordFallback(outcome, await recordFor(tabId, url), now());
    show(tabId, fallback ?? outcomeView(outcome));
  }

  async function fillTab(
    tab: Pick<chrome.tabs.Tab, 'id' | 'url'>,
    packetId?: number,
    onPhase?: (p: FillPhase) => void,
    options: FillOptions = {},
  ): Promise<ExecResult> {
    const tabId = tab.id;
    const url = tab.url ?? '';
    const token = await deps.loadToken();
    let outcome: TrackerOutcome;
    if (!token) outcome = blocked('no-token');
    else if (tabId === undefined || !url) outcome = blocked('no-packet');
    else outcome = await runFor(token, { id: tabId, url }, packetId, onPhase);
    if (tabId !== undefined) await remember(tabId, url, outcome, options.fromPanel === true);
    if (outcome.kind === 'filled') return outcome.exec;
    return failedExec(url, outcome.kind === 'ambiguous' ? AMBIGUOUS_FILL_MESSAGE : outcome.message);
  }

  /** The tab's record for this packet, or null. */
  async function packetRecord(tabId: number | undefined, packetId: number) {
    const record = tabId !== undefined ? await deps.store.get(tabId) : null;
    return record && record.packet.id === packetId ? record : null;
  }

  /** `tab`: the page the send was seen on (confirmation page), else the active tab. */
  async function doSubmit(
    packetId: number,
    tab?: Pick<chrome.tabs.Tab, 'id' | 'url'>,
  ): Promise<SubmitReply> {
    const token = await deps.loadToken();
    if (!token) return { ok: false, message: BLOCKED_MESSAGES['no-token'] };
    const at = tab ?? (await deps.activeTab());
    // D5: a send PURA pressed is logged as auto, by the confirmation page or by the user.
    const pressed = (await packetRecord(at?.id, packetId))?.auto?.state === 'clicked';
    const client = deps.makeClient(token);
    const post = (mode: 'auto' | 'manual') => client.postSubmitted(packetId, at?.url, mode);
    let res = await post(pressed ? 'auto' : 'manual');
    // The claim is gone since the press (revoked or rebuilt): the send is still logged, once, as manual.
    if (pressed && !res.ok && res.code === 'not_claimed') res = await post('manual');
    if (!res.ok) return { ok: false, message: submitError(res) };
    const applicationId = res.data.application_id;
    const message = submittedText(applicationId);
    if (at?.id !== undefined) {
      const next = await update(at.id, (current) => {
        if (!current || current.packet.id !== packetId) return null;
        const auto = current.auto;
        const logged = auto?.state === 'clicked' && {
          auto: { ...auto, state: 'logged' as const, message: loggedText(applicationId) },
        };
        return { ...current, applicationId, ...logged };
      });
      if (next) show(at.id, recordView(next.packet, next, now()));
    }
    return { ok: true, message, applicationId };
  }

  /** One POST per packet at a time: a double click shares the first request. */
  function submit(packetId: number, tab?: Pick<chrome.tabs.Tab, 'id' | 'url'>) {
    const running = inflight.get(packetId);
    if (running) return running;
    const p = doSubmit(packetId, tab).finally(() => inflight.delete(packetId));
    inflight.set(packetId, p);
    return p;
  }

  /**
   * Move the run of `record`'s fill from one of the `from` states to `auto`, and push the
   * view. Undefined (nothing written) when the tab was refilled or the run moved on.
   */
  async function transition(
    tabId: number,
    record: TabRecord,
    from: ReadonlyArray<AutoState | undefined>,
    auto: NonNullable<TabRecord['auto']>,
  ): Promise<TrackerView | undefined> {
    const next = await update(tabId, (current) =>
      sameFill(current, record) && from.includes(current.auto?.state) ? { ...current, auto } : null,
    );
    if (!next) return undefined;
    const view = recordView(next.packet, next, now());
    show(tabId, view);
    return view;
  }

  async function stopRun(
    tabId: number,
    record: TabRecord,
    stop: StopReason,
    from: ReadonlyArray<AutoState | undefined> = ['running'],
  ): Promise<AutoReply> {
    const auto = { state: 'stopped' as const, stop, message: STOP_MESSAGES[stop] };
    const view = await transition(tabId, record, from, auto);
    return view ? { ok: false, view } : { ok: false };
  }

  /** Still `running`: not cancelled, refilled or closed since the run started. */
  async function stillRunning(tabId: number, record: TabRecord): Promise<boolean> {
    const current = await deps.store.get(tabId);
    return sameFill(current, record) && current.auto?.state === 'running';
  }

  /**
   * The side panel's countdown ended (D3): check the page, decide, claim, press.
   * Nothing is claimed unless every stop passed, and nothing is pressed unless the
   * claim succeeded and was new (R12). A slot used by the claim stays used (D4).
   * The run is on record from its start (R13).
   */
  async function doAutoSubmit(packetId: number): Promise<AutoReply> {
    const tab = await deps.activeTab();
    if (tab?.id === undefined || !tab.url) return { ok: false };
    const tabId = tab.id;
    const record = await packetRecord(tabId, packetId);
    // Only a side-panel fill of this packet, and only one run per fill.
    if (!record || !record.fromPanel || record.auto) return { ok: false };
    if (!(await transition(tabId, record, [undefined], RUNNING))) return { ok: false };
    const { documentId, check } = await inspectFrame(tabId, record.frame);
    const decision = decide({ record, tabUrl: tab.url, documentId, now: now(), check });
    if (!decision.go) return stopRun(tabId, record, decision.stop);
    const token = await deps.loadToken();
    if (!token) return stopRun(tabId, record, 'tracker');
    if (!(await stillRunning(tabId, record))) return { ok: false };
    const claim = await deps.makeClient(token).claim(packetId);
    if (!claim.ok) return stopRun(tabId, record, claimStop(claim));
    if (claim.data.already_claimed) return stopRun(tabId, record, 'already-claimed');
    // `clicked` is written before the press, so a confirmation page that comes first is logged.
    const clicked = { state: 'clicked' as const, clickedAt: now(), message: MAY_HAVE_PRESSED };
    const view = await transition(tabId, record, ['running'], clicked);
    if (!view) return { ok: false };
    const press = await sendToFrame(
      tabId,
      record.frame!,
      { type: 'SUBMIT_PRESS' },
      pressReplySchema,
    );
    // Only the page's own "not pressed" stops; a lost or malformed answer keeps `clicked`.
    if (press && !press.pressed) {
      return stopRun(tabId, record, press.reason ?? 'submit-control', ['clicked']);
    }
    return { ok: true, view: views.get(tabId) ?? view };
  }

  /** One run per packet at a time, like `submit`. */
  function autoSubmit(packetId: number): Promise<AutoReply> {
    const running = autoInflight.get(packetId);
    if (running) return running;
    const p = doAutoSubmit(packetId).finally(() => autoInflight.delete(packetId));
    autoInflight.set(packetId, p);
    return p;
  }

  /** Cancel during the countdown, or while the run is still checking (before the claim). */
  async function cancelAuto(packetId: number): Promise<AutoReply> {
    const tab = await deps.activeTab();
    const record = await packetRecord(tab?.id, packetId);
    if (tab?.id === undefined || !record) return { ok: false };
    const reply = await stopRun(tab.id, record, 'cancelled', [undefined, 'running']);
    return reply.view ? { ...reply, ok: true } : { ok: false };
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
      case 'TRACKER_AUTO_SUBMIT':
        return autoSubmit(m.packetId);
      case 'TRACKER_AUTO_CANCEL':
        return cancelAuto(m.packetId);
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
      // The hint is for the packet's posting only, never another job's page. The record is
      // read at write time and only the hint changes here (R13).
      if (!looksSubmitted(url)) return;
      const next = await update(tabId, (current) =>
        current && withinPosting(current, url) ? { ...current, submitHint: true } : null,
      );
      if (!next) return;
      views.set(tabId, recordView(next.packet, next, now()));
      push({ type: 'TRACKER_SUBMIT_HINT', tabId });
      // D5: a confirmation page soon after PURA's press is the proof of sending.
      const auto = next.auto;
      const recent = auto?.clickedAt !== undefined && now() - auto.clickedAt <= CONFIRM_WINDOW_MS;
      if (auto?.state === 'clicked' && recent) await submit(next.packet.id, { id: tabId, url });
    },
    async onTabRemoved(tabId) {
      views.delete(tabId);
      await deps.store.remove(tabId);
    },
  };
}
