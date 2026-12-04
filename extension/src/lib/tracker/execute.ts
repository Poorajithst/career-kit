/**
 * Tracker fill executor (service worker only). It mirrors upstream
 * `executeFill`'s injection and frame choice, with the tracker path's fail-closed
 * rules on top:
 * - the fill goes to the tab the packet was looked up for, and only while that tab
 *   still shows the same URL;
 * - frames are vetted on the origin their content script reports (page JS cannot change it), and
 *   DETECT_FORM / FILL are pinned to the vetted `documentId`; no documentId, no fill;
 * - the FILL message carries the packet's fill map, answer bank and profile data
 *   with `strict: true`, and nothing else (never the token);
 * - a content-script error reply is an error, not a partial success.
 * No preset, no stored files, no Mira defaults, no application history write.
 */
import {
  createFailedFillResult,
  isRestrictedFillUrl,
  type FillResultSummary,
} from '@/lib/fill-result';
import type { Settings } from '@/lib/settings';
import type { FieldResult } from '@/lib/autofill/types';
import {
  blockedFrameLogs,
  frameSendOptions,
  pickFillFrame,
  thirdPartyFrameWarning,
  type FrameBinding,
} from './frame-policy';
import type { ExecInput, ExecResult } from './fill';

export type FillPhase = 'injected' | 'filling';

/** Wait after injection for the content script listener; mirrors upstream `executeFill`. */
export const INJECT_SETTLE_MS = 200;

/** Upstream content scripts, in upstream's injection order (page script in the MAIN world). */
export const PAGE_SCRIPT_FILE = 'content-scripts/page-script.js';
export const CONTENT_SCRIPT_FILE = 'content-scripts/content.js';

/**
 * FILL reached the page but no report came back (the page navigated, e.g. iCIMS
 * submitting its own upload form when the resume is attached, or the content script
 * failed mid-fill). Fields may be partly filled.
 */
export const LOST_REPLY_MESSAGE =
  'Fill was sent but the page did not report back; check every field and fill blanks yourself';

/** content.ts refuses these payloads before touching the page. */
const REFUSED_BEFORE_FILL = new Set([
  'Invalid fillMap',
  'fillMap too large',
  'fillMap value too large',
]);

/** Chrome's errors for a message that was never delivered (vs. a reply that was lost). */
const NOT_DELIVERED =
  /Receiving end does not exist|No frame with id|No tab with id|Invalid document/i;

export interface ExecutorDeps {
  ensureOffscreen: () => Promise<void>;
  loadSettings: () => Promise<Settings>;
  /** Wait after injection for the content script listener (upstream: 200 ms). */
  settleMs?: number;
}

export type TrackerExecutor = (
  input: ExecInput,
  target: { id: number; url: string; binding?: FrameBinding },
  onPhase?: (phase: FillPhase) => void,
) => Promise<ExecResult>;

/** A tracker fill that put nothing on the page, in the fill bar's shape. */
export function failedExec(pageUrl: string, message: string): ExecResult {
  const result = createFailedFillResult('unexpected');
  result.failure = { ...result.failure!, title: 'Nothing was filled', message };
  return { result, logs: [], pageUrl, error: message };
}

function lostReply(pageUrl: string): ExecResult {
  const result = createFailedFillResult('unexpected');
  result.failure = {
    ...result.failure!,
    title: 'Fill report lost',
    message: LOST_REPLY_MESSAGE,
    retryable: false,
  };
  return { result, logs: [], pageUrl, error: LOST_REPLY_MESSAGE, lostReply: true };
}

function failedCode(pageUrl: string, result: FillResultSummary): ExecResult {
  return { result, logs: [], pageUrl, error: result.failure!.message };
}

async function inject(tabId: number): Promise<string | null> {
  const errors: string[] = [];
  const run = (files: string[], world?: chrome.scripting.ExecutionWorld) =>
    chrome.scripting
      .executeScript({ target: { tabId, allFrames: true }, files, ...(world ? { world } : {}) })
      .then(() => true)
      .catch((e: unknown) => {
        errors.push(e instanceof Error ? e.message : String(e));
        return false;
      });
  await run([PAGE_SCRIPT_FILE], 'MAIN' as chrome.scripting.ExecutionWorld);
  const content = await run([CONTENT_SCRIPT_FILE]);
  return content ? null : errors.join(' | ');
}

interface FillReply {
  result?: Partial<FillResultSummary> & { logs?: FieldResult[] };
  error?: string;
  /** Set by `sendFill` when the message was never delivered. */
  notDelivered?: string;
}

/** FILL reached the content script and it did not refuse the payload. */
function delivered(reply: FillReply | undefined): boolean {
  if (reply?.notDelivered) return false;
  return !(reply?.error && REFUSED_BEFORE_FILL.has(reply.error));
}

function toExecResult(
  reply: FillReply | undefined,
  pageUrl: string,
  blocked: string[],
): ExecResult {
  if (reply?.notDelivered) {
    return failedExec(pageUrl, `The page did not take the fill (${reply.notDelivered}).`);
  }
  if (reply?.error && REFUSED_BEFORE_FILL.has(reply.error)) return failedExec(pageUrl, reply.error);
  const res = reply?.result;
  if (!res || reply?.error) return lostReply(pageUrl);
  if (res.failure)
    return { result: res as FillResultSummary, logs: [], pageUrl, error: res.failure.message };
  return {
    result: {
      filled: res.filled ?? 0,
      failed: res.failed ?? 0,
      skipped: res.skipped ?? 0,
      total: res.total ?? 0,
      durationMs: res.durationMs,
      mlAvailable: res.mlAvailable,
      ats: res.ats,
      totalFormElements: res.totalFormElements,
    },
    logs: [...(res.logs ?? []), ...(blockedFrameLogs(blocked) as unknown as FieldResult[])],
    pageUrl,
    error: null,
  };
}

export function createTrackerExecutor(deps: ExecutorDeps): TrackerExecutor {
  return async (input, target, onPhase) => {
    const { id: tabId, url: pageUrl } = target;
    const tab = await chrome.tabs.get(tabId).catch(() => undefined);
    if (!tab || tab.url !== pageUrl) {
      return failedExec(pageUrl, 'The page changed before the fill started; nothing was filled.');
    }
    if (isRestrictedFillUrl(pageUrl))
      return failedCode(pageUrl, createFailedFillResult('restricted-page'));

    const injectError = await inject(tabId);
    if (injectError !== null) {
      return failedCode(pageUrl, createFailedFillResult('injection-failed', injectError));
    }
    await new Promise((r) => setTimeout(r, deps.settleMs ?? INJECT_SETTLE_MS));
    onPhase?.('injected');

    const frames = await chrome.webNavigation.getAllFrames({ tabId }).catch(() => null);
    if (!frames)
      return failedExec(pageUrl, "Could not list the page's frames; nothing was filled.");
    const choice = await pickFillFrame(
      frames,
      (frameId, documentId) =>
        chrome.tabs.sendMessage(
          tabId,
          { type: 'DETECT_FORM' },
          frameSendOptions(frameId, documentId),
        ),
      target.binding,
    );
    if (choice.frameId === null) {
      return choice.blockedOrigins.length > 0
        ? failedExec(pageUrl, thirdPartyFrameWarning(choice.blockedOrigins))
        : failedCode(pageUrl, createFailedFillResult('no-form-detected'));
    }
    if (choice.documentId === undefined) {
      return failedExec(pageUrl, "Could not pin the form's document; nothing was filled.");
    }

    const settings = await deps.loadSettings();
    if (!settings.mlDisabled) await deps.ensureOffscreen();
    onPhase?.('filling');

    const message = {
      type: 'FILL',
      fillMap: input.fillMap,
      answerBank: input.answerBank,
      profile: input.profileData,
      strict: true,
      settings: { mlDisabled: settings.mlDisabled, verboseLogging: settings.verboseLogging },
    };
    const reply = await chrome.tabs
      .sendMessage(tabId, message, { frameId: choice.frameId, documentId: choice.documentId })
      .catch((e: unknown): FillReply => {
        const text = e instanceof Error ? e.message : String(e);
        return NOT_DELIVERED.test(text) ? { notDelivered: text } : { error: text };
      });
    const res = toExecResult(reply as FillReply, pageUrl, choice.blockedOrigins);
    // The auto-submit messages go to this frame and document only (contract §9).
    return delivered(reply as FillReply)
      ? { ...res, frame: { frameId: choice.frameId, documentId: choice.documentId } }
      : res;
  };
}
