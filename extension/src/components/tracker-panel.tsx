/**
 * Tracker packet card above the fill bar (contract §3.2, §3.5).
 * Renders nothing unless tracker mode is on (a token is saved).
 *
 * Marking a packet submitted takes two clicks inside the panel ("I submitted this",
 * then the confirm button); nothing else in the extension can mark it submitted.
 */
import { useEffect, useState } from 'react';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { useTracker, type UseTracker } from '@/hooks/use-tracker';
import type { PacketSummary, UnmatchedItem } from '@/lib/tracker/types';

const CARD = 'mx-4 mt-2 mb-1 rounded-md border border-border px-3 py-2 text-[12px] space-y-1.5';

function PacketCard({ packet }: { packet: PacketSummary }) {
  return (
    <div className="space-y-0.5">
      <div className="font-medium text-foreground">{`${packet.employer}: ${packet.title}`}</div>
      <div className="text-foreground/50">{`Packet #${packet.id} · ${packet.status} · ${packet.ats}`}</div>
      {packet.generic && (
        <div className="inline-block rounded bg-amber-500/15 px-1.5 py-0.5 text-[11px] font-medium text-amber-700 dark:text-amber-300">
          generic fill: check every field
        </div>
      )}
      {packet.account_email && (
        <div className="text-foreground/70">{`Sign in with ${packet.account_email}`}</div>
      )}
    </div>
  );
}

function Leftovers({ items, replyLost }: { items: UnmatchedItem[]; replyLost: boolean }) {
  if (replyLost) {
    // The page never said what it filled, so there is no list to trust.
    return (
      <div className="pt-1">
        <div className="text-[11px] text-foreground/50">
          EEO questions are always yours to answer.
        </div>
      </div>
    );
  }
  return (
    <div className="pt-1">
      <div className="font-medium text-foreground/80">Fill these yourself</div>
      {items.length > 0 ? (
        <ul className="list-disc pl-4 text-foreground/70">
          {items.map((item, i) => (
            <li key={`${i}-${item.label}`}>
              {item.label}
              {item.reason === 'hidden' && (
                <span className="text-foreground/40"> (hidden on the page)</span>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <div className="text-foreground/50">Nothing was left over.</div>
      )}
      <div className="text-[11px] text-foreground/50">
        EEO questions are always yours to answer.
      </div>
    </div>
  );
}

function SubmitControl({ t }: { t: UseTracker }) {
  const [confirming, setConfirming] = useState(false);
  if (!t.packet) return null;
  if (t.state === 'submitted') return <div role="status">{t.message}</div>;
  return (
    <div className="space-y-1 pt-1">
      {!confirming && (
        <Button
          size="sm"
          variant={t.submitHint ? 'default' : 'outline'}
          onClick={() => setConfirming(true)}
        >
          I submitted this
        </Button>
      )}
      {t.submitHint && !confirming && (
        <div className="text-[11px] text-foreground/60">Looks like the form was sent.</div>
      )}
      {confirming && (
        <div className="space-y-1">
          <div>{`Only press this after you clicked Submit on the employer's form. This logs packet #${t.packet.id} as submitted in the tracker.`}</div>
          <div className="flex gap-2">
            <Button
              size="sm"
              disabled={t.submitting}
              onClick={() => void t.markSubmitted().then(() => setConfirming(false))}
            >
              Yes, log it as submitted
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setConfirming(false)}>
              Cancel
            </Button>
          </div>
        </div>
      )}
      {t.submitError && (
        <div role="alert" className="text-destructive">
          {t.submitError}
        </div>
      )}
    </div>
  );
}

function Picker({ t }: { t: UseTracker }) {
  return (
    <div className="space-y-1">
      <div>More than one packet matches this page. Pick one:</div>
      {(t.candidates ?? []).map((c) => (
        <Button
          key={c.packet_id}
          size="sm"
          variant="outline"
          className="w-full justify-start whitespace-normal text-left h-auto py-1"
          onClick={() => void t.pick(c.packet_id)}
        >
          {`Use packet #${c.packet_id} (${c.employer}: ${c.title})`}
        </Button>
      ))}
    </div>
  );
}

interface TrackerPanelProps {
  /** Tracker mode needs no Mira profile, so the fill button is enabled while it is on. */
  onModeChange?: (mode: 'off' | 'on') => void;
}

export function TrackerPanel({ onModeChange }: TrackerPanelProps = {}) {
  const t = useTracker();
  useEffect(() => onModeChange?.(t.mode), [onModeChange, t.mode]);
  if (t.mode !== 'on') return null;
  const afterFill = t.state === 'filled' || t.state === 'submitted';
  return (
    <section aria-label="Tracker packet" className={cn(CARD)}>
      {t.state === 'loading' && <div className="text-foreground/50">Checking the tracker…</div>}
      {t.state === 'blocked' && (
        <div role="alert" className="text-destructive">
          {t.message}
        </div>
      )}
      {t.state === 'ambiguous' && <Picker t={t} />}
      {t.packet && <PacketCard packet={t.packet} />}
      {t.state === 'filled' && t.message && <div className="text-foreground/70">{t.message}</div>}
      {afterFill && <Leftovers items={t.unmatched} replyLost={t.replyLost} />}
      {t.packet && <SubmitControl t={t} />}
    </section>
  );
}
