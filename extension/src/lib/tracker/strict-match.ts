/**
 * Strict answer-bank matching for tracker fills (contract §5.2).
 * A label matches a bank question only when the normalized label contains the
 * normalized question. One direction, first entry wins, no ML fallback. Questions
 * too short to mean anything are skipped, and EEO questions never get a bank answer.
 */
import type { AnswerEntry } from '@/lib/schema';
import { isEeoText, isUsableMatch, normalizeMatch } from './normalize';

export function strictAnswerMatches(labels: string[], bank: AnswerEntry[]): Map<string, string> {
  const result = new Map<string, string>();
  const questions = bank
    .map((entry) => ({ norm: normalizeMatch(entry.question), answer: entry.answer }))
    .filter((q) => isUsableMatch(q.norm) && q.answer);
  for (const label of labels) {
    if (isEeoText(label)) continue;
    const labelNorm = normalizeMatch(label);
    const hit = questions.find((q) => labelNorm.includes(q.norm));
    if (hit) result.set(label, hit.answer);
  }
  return result;
}
