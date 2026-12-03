/**
 * Tracker fills use the answer bank in strict mode (fork, contract §5.2):
 * one-direction substring match on normalized text, no ML, no short or EEO matches.
 */
import { matchAnswerBank } from '../pipeline';

const sendMessage = vi.fn(async () => ({ matches: [{ fieldLabel: 'Work', questionIndex: 0 }] }));

beforeEach(() => {
  sendMessage.mockClear();
  globalThis.chrome = {
    ...globalThis.chrome,
    runtime: { ...globalThis.chrome?.runtime, sendMessage },
  } as unknown as typeof chrome;
});

const bank = (question: string, answer = 'Yes') => [{ question, answer }];

describe('matchAnswerBank strict', () => {
  it('matches when the label contains the question', async () => {
    const label = 'Are you open to working in-person 3 days a week?';
    const r = await matchAnswerBank([label], bank('are you open to working in-person'), true);
    expect(r.get(label)).toBe('Yes');
  });

  it('normalizes case, punctuation, whitespace and NFKC on both sides', async () => {
    const label = 'ARE  you\nopen to — working ｉｎ\u2011person?';
    const r = await matchAnswerBank([label], bank('Are you open to working in-person'), true);
    expect(r.get(label)).toBe('Yes');
  });

  it('does not match in the other direction ("Work" vs a longer question)', async () => {
    const strict = await matchAnswerBank(['Work'], bank('why do you want to work here'), true);
    expect(strict.size).toBe(0);
    const loose = await matchAnswerBank(['Work'], bank('why do you want to work here'));
    expect(loose.get('Work')).toBe('Yes');
  });

  it('never asks the ML matcher', async () => {
    await matchAnswerBank(['Unrelated', 'Other'], bank('why do you want to work here'), true);
    expect(sendMessage).not.toHaveBeenCalled();
  });

  it('non-strict still asks the ML matcher for unmatched labels', async () => {
    await matchAnswerBank(['Unrelated'], bank('why do you want to work here'));
    expect(sendMessage).toHaveBeenCalledWith(expect.objectContaining({ type: 'ML_MATCH_ANSWERS' }));
  });

  it('ignores a question that normalizes to fewer than 3 characters', async () => {
    const r = await matchAnswerBank(['Anything at all?', 'a'], bank('?!'), true);
    expect(r.size).toBe(0);
    const r2 = await matchAnswerBank(['Anything at all?'], bank('a b'), true);
    expect(r2.size).toBe(0);
  });

  it('never answers an EEO question from the bank', async () => {
    const label = 'Please describe your gender identity';
    const r = await matchAnswerBank([label], bank('please describe'), true);
    expect(r.size).toBe(0);
  });

  it('first matching entry wins', async () => {
    const label = 'Why do you want to join this team?';
    const r = await matchAnswerBank(
      [label],
      [
        { question: 'join this team', answer: 'packet' },
        { question: 'why do you want', answer: 'profile' },
      ],
      true,
    );
    expect(r.get(label)).toBe('packet');
  });
});
