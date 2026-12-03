/**
 * Side-panel view of the tracker packet for the active tab.
 *
 * The side panel never reads the token and never calls the tracker: it asks the
 * service worker (TRACKER_LOOKUP / TRACKER_PICK / TRACKER_SUBMITTED) and listens on
 * the tracker port for TRACKER_STATE, TRACKER_SUBMIT_HINT and TRACKER_MODE pushes.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { TRACKER_PORT } from '@/lib/tracker/messages';
import type { LookupReply, SubmitReply, TrackerView } from '@/lib/tracker/service';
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
  message?: string;
  submitHint: boolean;
  reportSaved?: boolean;
  /** FILL was sent but the page never reported back, so the result is unknown. */
  replyLost: boolean;
  submitting: boolean;
  submitError?: string;
  pick(id: number): Promise<void>;
  markSubmitted(): Promise<void>;
}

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
  const tabId = useRef<number | null>(null);
  const inflight = useRef(false);

  const apply = useCallback((reply: unknown) => {
    if (!isLookupReply(reply)) return setSnap({ mode: 'off', view: null });
    if (reply.mode === 'off') return setSnap({ mode: 'off', view: null });
    tabId.current = reply.tabId;
    setSubmitError(undefined);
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

  const view = snap.view;
  return {
    mode: snap.mode,
    state: view ? view.state : 'loading',
    packet: view?.packet,
    candidates: view?.candidates,
    unmatched: view?.unmatched ?? [],
    message: view?.message,
    submitHint: view?.submitHint ?? false,
    reportSaved: view?.reportSaved,
    replyLost: view?.replyLost === true,
    submitting,
    submitError,
    pick,
    markSubmitted,
  };
}
