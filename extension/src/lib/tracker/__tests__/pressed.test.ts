import { localStamp, pressedWarning } from '../pressed';

describe('pressed', () => {
  it('localStamp shows a UTC stamp as local YYYY-MM-DD HH:MM', () => {
    const d = new Date('2026-11-29T20:45:00Z');
    const two = (n: number) => String(n).padStart(2, '0');
    const want = `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())} ${two(d.getHours())}:${two(d.getMinutes())}`;
    expect(localStamp('2026-11-29T20:45:00Z')).toBe(want);
  });

  it('localStamp returns anything it cannot read as given', () => {
    expect(localStamp('not a time')).toBe('not a time');
  });

  it('pressedWarning names the time and never says whether the form went through', () => {
    const text = pressedWarning('2026-11-29T20:45:00Z');
    expect(text).toBe(
      `PURA pressed Submit for this packet on ${localStamp('2026-11-29T20:45:00Z')}. Check the employer's site before you submit it again.`,
    );
  });
});
