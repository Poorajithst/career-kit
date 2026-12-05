/**
 * A packet PURA pressed Submit for before (contract §3.2 `packet.pressed_at`, kit-1.4).
 * The tracker keeps every press in an append-only log, so a revoke or a rebuild does not
 * hide it; the panel warns before the user submits the same packet again.
 */

const two = (n: number) => String(n).padStart(2, '0');

/** A UTC stamp as local `YYYY-MM-DD HH:MM`; anything unreadable is returned as given. */
export function localStamp(stamp: string): string {
  const d = new Date(stamp);
  if (Number.isNaN(d.getTime())) return stamp;
  const date = `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
  return `${date} ${two(d.getHours())}:${two(d.getMinutes())}`;
}

/** The panel's warning line. It never says whether the form went through. */
export function pressedWarning(stamp: string): string {
  return `PURA pressed Submit for this packet on ${localStamp(stamp)}. Check the employer's site before you submit it again.`;
}
