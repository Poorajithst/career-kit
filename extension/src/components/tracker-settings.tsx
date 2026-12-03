/**
 * Settings → Tracker. The token goes to the service worker
 * (TRACKER_TOKEN_SET), which validates and stores it; this page never reads it
 * back, never logs it, and clears the field after every save attempt.
 */
import { useCallback, useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import type { TestReply } from '@/lib/tracker/service';

type Reply = { ok?: boolean; message?: string; mode?: 'on' | 'off' } | undefined;

/** Run one service-worker request; a missing or failed answer is `undefined`. */
async function ask(send: () => Promise<unknown>): Promise<Reply> {
  try {
    return (await send()) as Reply;
  } catch {
    return undefined;
  }
}

const NO_ANSWER = 'The extension did not answer; reload it and try again.';

/** Where the token lives in the kit and how the user reads it in their own terminal. */
export const TOKEN_HINT =
  'Paste the token from me/.autofill_token. To see it, run python3 engine/ct.py autofill-token --show in your own terminal.';

export function TrackerSettings() {
  const [draft, setDraft] = useState('');
  const [saved, setSaved] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    void ask(() => chrome.runtime.sendMessage({ type: 'TRACKER_MODE' })).then((r) =>
      setSaved(r?.mode === 'on'),
    );
  }, []);

  const save = useCallback(async () => {
    const token = draft.trim();
    setDraft('');
    if (!token) return;
    setBusy(true);
    const reply = await ask(() => chrome.runtime.sendMessage({ type: 'TRACKER_TOKEN_SET', token }));
    setBusy(false);
    if (reply?.ok) {
      setSaved(true);
      setStatus(null);
    } else {
      setStatus(reply?.message ?? NO_ANSWER);
    }
  }, [draft]);

  const clear = useCallback(async () => {
    setDraft('');
    const reply = await ask(() => chrome.runtime.sendMessage({ type: 'TRACKER_TOKEN_CLEAR' }));
    if (reply?.ok) setSaved(false);
    setStatus(reply?.ok ? 'Token cleared' : NO_ANSWER);
  }, []);

  const test = useCallback(async () => {
    setBusy(true);
    const reply = (await ask(() => chrome.runtime.sendMessage({ type: 'TRACKER_TEST' }))) as
      | TestReply
      | undefined;
    setBusy(false);
    setStatus(reply?.message ?? NO_ANSWER);
  }, []);

  return (
    <div data-tracker-settings className="space-y-2 py-1.5">
      <div className="text-[10px] text-foreground/40 leading-snug">{TOKEN_HINT}</div>
      <div className="text-[10px] text-foreground/40 leading-snug">
        With a token saved, every fill uses the tracker packet for the page, and nothing is filled
        when there is none.
      </div>
      <Input
        type="password"
        autoComplete="off"
        spellCheck={false}
        aria-label="Tracker token"
        placeholder={saved ? 'Token saved; paste a new one to replace it' : 'Tracker token'}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
      />
      <div className="flex flex-wrap gap-2">
        <Button size="xs" onClick={() => void save()} disabled={busy || !draft.trim()}>
          Save token
        </Button>
        <Button size="xs" variant="outline" onClick={() => void clear()} disabled={busy}>
          Clear token
        </Button>
        <Button size="xs" variant="outline" onClick={() => void test()} disabled={busy}>
          Test connection
        </Button>
      </div>
      {saved && <div className="text-[11px] text-foreground/60">Token saved</div>}
      {status && (
        <div role="status" className="text-[11px] text-foreground/70">
          {status}
        </div>
      )}
    </div>
  );
}
