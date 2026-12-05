/**
 * Side-panel view of the tracker packet for the active tab.
 *
 * The side panel never reads the token and never calls the tracker: it asks the
 * service worker (TRACKER_LOOKUP / TRACKER_PICK / TRACKER_SUBMITTED, and at the end of
 * the auto-submit countdown TRACKER_AUTO_SUBMIT or on Cancel TRACKER_AUTO_CANCEL) and
 * listens on the tracker port for TRACKER_STATE, TRACKER_SUBMIT_HINT and TRACKER_MODE pushes.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { TRACKER_PORT } from '@/lib/tracker/messages';
import type { AutoReply, LookupReply, SubmitReply, TrackerView } from '@/lib/tracker/service';
import type { Candidate, PacketSummary, UnmatchedItem } from '@/lib/tracker/types';

export type TrackerPanelState =
  | 'loading'
  | 'matched'
  | 'ambiguous'
  | 'blocked'
  | 'filled'
  | 'submitted';

export interface UseTracker {
  mode: 'off' | 'on';
  state: TrackerPanelState;
  packet?: PacketSummary;
  candidates?: Candidate[];
  unmatched: UnmatchedItem[];
  /** Fields filled from a classifier guess (F3): check them. */
  guessed: string[];
  message?: string;
  submitHint: boolean;
  reportSaved?: boolean;
  /** FILL was sent but the page never reported back, so the result is unknown. */
  replyLost: boolean;
  submitting: boolean;
  submitError?: string;
  /** Auto-submit for this fill (countdown offer, or how the run ended). */
  auto?: TrackerView['auto'];
  /**
   * From the end of the countdown (or Cancel) until a new view arrives. `not-started`: the
   * service worker answered a well-formed `{ok: false}`; `unknown`: no usable answer (R14).
   */
  autoLocal?: 'running' | 'cancelling' | 'not-started' | 'unknown';
  pick(id: number): Promise<void>;
  markSubmitted(): Promise<void>;
  /** End of the countdown: the service worker checks, claims and presses (D3). */
  autoSubmit(packetId: number): Promise<void>;
  cancelAuto(packetId: number): Promise<void>;
}

/** Shown when the service worker answered a well-formed `{ok: false}`: nothing ran. */
export const AUTO_NOT_STARTED =
  'PURA did not start the submit. Check the form and submit it yourself.';

/** Shown when the countdown's end got no usable answer: the run may have pressed Submit (R14). */
export const AUTO_UNKNOWN =
  "PURA may have pressed Submit. Check the employer's page before you submit it yourself, so it is not sent twice.";

const isRefusal = (reply: unknown): boolean =>
  !!reply &&
  typeof reply === 'object' &&
  (reply as { ok?: unknown }).ok === false &&
  (reply as { view?: unknown }).view === undefined;

interface Snapshot {
  mode: 'off' | 'on';
  view: TrackerView | null;
}

const LOADING: Snapshot = { mode: 'off', view: null };

function isLookupReply(reply: unknown): reply is LookupReply {
  const mode = (reply as { mode?: unknown } | null)?.mode;
  return mode === 'off' || (mode === 'on' && !!(reply as { view?: unknown }).view);
}

/** Port pushes; reconnects with backoff when the service worker restarts. */
function usePortPushes(onPush: (msg: Record<string, unknown>) => void): void {
  const handler = useRef(onPush);
  useEffect(() => {
    handler.current = onPush;
  });
  useEffect(() => {
    let disposed = false;
    let port: chrome.runtime.Port | null = null;
    let delay = 500;
    const connect = () => {
      if (disposed) return;
      port = chrome.runtime.connect({ name: TRACKER_PORT });
      port.onMessage.addListener((msg: Record<string, unknown>) => {
        delay = 500;
        handler.current(msg);
      });
      port.onDisconnect.addListener(() => {
        port = null;
        if (disposed) return;
        setTimeout(connect, delay);
        delay = Math.min(delay * 2, 30_000);
      });
    };
    connect();
    return () => {
      disposed = true;
      port?.disconnect();
    };
  }, []);
}

export function useTracker(): UseTracker {
  const [snap, setSnap] = useState<Snapshot>(LOADING);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | undefined>();
  const [autoLocal, setAutoLocal] = useState<UseTracker['autoLocal']>();
  const tabId = useRef<number | null>(null);
  const inflight = useRef(false);

  const apply = useCallback((reply: unknown) => {
    if (!isLookupReply(reply)) return setSnap({ mode: 'off', view: null });
    if (reply.mode === 'off') return setSnap({ mode: 'off', view: null });
    tabId.current = reply.tabId;
    setSubmitError(undefined);
    setAutoLocal(undefined);
    setSnap({ mode: 'on', view: reply.view });
  }, []);

  const refresh = useCallback(async () => {
    try {
      apply(await chrome.runtime.sendMessage({ type: 'TRACKER_LOOKUP' }));
    } catch {
      setSnap({ mode: 'off', view: null });
    }
  }, [apply]);

  useEffect(() => {
    void refresh();
    const onActivated = () => void refresh();
    // Only the tab the panel shows; another tab navigating must not replace the view.
    const onUpdated = (id: number, change: { url?: string }) => {
      if (change.url && id === tabId.current) void refresh();
    };
    chrome.tabs.onActivated.addListener(onActivated);
    chrome.tabs.onUpdated.addListener(onUpdated);
    return () => {
      chrome.tabs.onActivated.removeListener(onActivated);
      chrome.tabs.onUpdated.removeListener(onUpdated);
    };
  }, [refresh]);

  usePortPushes((msg) => {
    if (msg.type === 'TRACKER_MODE') return void refresh();
    if (msg.tabId !== tabId.current) return;
    if (msg.type === 'TRACKER_STATE' && msg.view) {
      setSubmitError(undefined);
      setAutoLocal(undefined);
      setSnap({ mode: 'on', view: msg.view as TrackerView });
    }
    if (msg.type === 'TRACKER_SUBMIT_HINT') {
      setSnap((s) => (s.view ? { ...s, view: { ...s.view, submitHint: true } } : s));
    }
  });

  const pick = useCallback(
    async (id: number) => {
      setSnap((s) => ({ ...s, view: null }));
      try {
        apply(await chrome.runtime.sendMessage({ type: 'TRACKER_PICK', packetId: id }));
      } catch {
        await refresh();
      }
    },
    [apply, refresh],
  );

  const packet = snap.view?.packet;
  const markSubmitted = useCallback(async () => {
    if (!packet || inflight.current) return;
    inflight.current = true;
    setSubmitting(true);
    try {
      const reply = (await chrome.runtime.sendMessage({
        type: 'TRACKER_SUBMITTED',
        packetId: packet.id,
      })) as SubmitReply | undefined;
      if (reply?.ok) {
        setSnap((s) =>
          s.view ? { ...s, view: { ...s.view, state: 'submitted', message: reply.message } } : s,
        );
      } else {
        setSubmitError(reply?.message ?? 'The service worker did not answer; nothing was logged.');
      }
    } catch {
      setSubmitError('The service worker did not answer; nothing was logged.');
    } finally {
      inflight.current = false;
      setSubmitting(false);
    }
  }, [packet]);

  /** Auto-submit replies carry the new view for this tab; no view means nothing ran. */
  const sendAuto = useCallback(
    async (type: 'TRACKER_AUTO_SUBMIT' | 'TRACKER_AUTO_CANCEL', packetId: number) => {
      setAutoLocal(type === 'TRACKER_AUTO_SUBMIT' ? 'running' : 'cancelling');
      let reply: unknown;
      try {
        reply = await chrome.runtime.sendMessage({ type, packetId });
      } catch {
        reply = undefined;
      }
      const view = (reply as AutoReply | undefined)?.view;
      if (view) {
        setSnap((s) => (s.mode === 'on' ? { ...s, view } : s));
        setAutoLocal(undefined);
      } else {
        // Cancel never sent TRACKER_AUTO_SUBMIT, so nothing can have been pressed from it.
        const known = type === 'TRACKER_AUTO_CANCEL' || isRefusal(reply);
        setAutoLocal(known ? 'not-started' : 'unknown');
      }
    },
    [],
  );
  const autoSubmit = useCallback(
    (packetId: number) => sendAuto('TRACKER_AUTO_SUBMIT', packetId),
    [sendAuto],
  );
  const cancelAuto = useCallback(
    (packetId: number) => sendAuto('TRACKER_AUTO_CANCEL', packetId),
    [sendAuto],
  );

  const view = snap.view;
  return {
    mode: snap.mode,
    state: view ? view.state : 'loading',
    packet: view?.packet,
    candidates: view?.candidates,
    unmatched: view?.unmatched ?? [],
    guessed: view?.guessed ?? [],
    message: view?.message,
    submitHint: view?.submitHint ?? false,
    reportSaved: view?.reportSaved,
    replyLost: view?.replyLost === true,
    submitting,
    submitError,
    auto: view?.auto,
    autoLocal,
    pick,
    markSubmitted,
    autoSubmit,
    cancelAuto,
  };
}
