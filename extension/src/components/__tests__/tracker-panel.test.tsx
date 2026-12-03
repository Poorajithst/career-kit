import { act, render, screen, fireEvent, waitFor } from '@testing-library/react';
import { TrackerPanel } from '../tracker-panel';
import match200 from '@/lib/tracker/__tests__/fixtures/match-200.json';
import ambiguous409 from '@/lib/tracker/__tests__/fixtures/ambiguous-409.json';
import { OFFLINE_MESSAGE } from '@/lib/tracker/client';

type Msg = { type: string } & Record<string, unknown>;
type Handler = (msg: Msg) => unknown;

const PACKET = match200.packet;

function view(over: Record<string, unknown> = {}) {
  return { state: 'matched', packet: PACKET, unmatched: [], submitHint: false, ...over };
}

function setupChrome(handler: Handler) {
  const pushes: Array<(m: unknown) => void> = [];
  const activated: Array<() => void> = [];
  const updated: Array<(id: number, change: { url?: string }) => void> = [];
  const sendMessage = vi.fn(async (m: Msg) => handler(m));
  vi.stubGlobal('chrome', {
    ...(globalThis as unknown as { chrome: typeof chrome }).chrome,
    runtime: {
      sendMessage,
      connect: vi.fn(() => ({
        onMessage: { addListener: (fn: (m: unknown) => void) => pushes.push(fn) },
        onDisconnect: { addListener: vi.fn() },
        disconnect: vi.fn(),
        postMessage: vi.fn(),
      })),
    },
    tabs: {
      onActivated: { addListener: (fn: () => void) => activated.push(fn), removeListener: vi.fn() },
      onUpdated: {
        addListener: (fn: (id: number, change: { url?: string }) => void) => updated.push(fn),
        removeListener: vi.fn(),
      },
    },
  });
  const push = (m: unknown) => act(() => pushes.forEach((fn) => fn(m)));
  const sent = (type: string) => sendMessage.mock.calls.filter(([m]) => m.type === type);
  return { sendMessage, push, sent, activated, updated };
}

const lookup = (v: Record<string, unknown>) => ({ mode: 'on', tabId: 5, view: v });

afterEach(() => vi.unstubAllGlobals());

describe('TrackerPanel', () => {
  it('renders nothing when tracker mode is off', async () => {
    const c = setupChrome(() => ({ mode: 'off' }));
    const { container } = render(<TrackerPanel />);
    await waitFor(() => expect(c.sent('TRACKER_LOOKUP')).toHaveLength(1));
    expect(container).toBeEmptyDOMElement();
  });

  it('shows blocked message and no submit button when offline', async () => {
    setupChrome(() =>
      lookup({
        state: 'blocked',
        reason: 'offline',
        message: OFFLINE_MESSAGE,
        unmatched: [],
        submitHint: false,
      }),
    );
    render(<TrackerPanel />);
    expect(await screen.findByText(OFFLINE_MESSAGE)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /I submitted this/ })).not.toBeInTheDocument();
  });

  it('shows the profile-not-approved message', async () => {
    const message = 'profile.yaml is not approved yet; nothing was filled.';
    setupChrome(() =>
      lookup({
        state: 'blocked',
        reason: 'profile-not-approved',
        message,
        unmatched: [],
        submitHint: false,
      }),
    );
    render(<TrackerPanel />);
    expect(await screen.findByText(message)).toBeInTheDocument();
  });

  it('ambiguous lists candidates and pick sends TRACKER_PICK with packetId 12', async () => {
    const c = setupChrome((m) =>
      m.type === 'TRACKER_LOOKUP'
        ? lookup({
            state: 'ambiguous',
            candidates: ambiguous409.data.candidates,
            unmatched: [],
            submitHint: false,
          })
        : lookup(view({ state: 'filled' })),
    );
    render(<TrackerPanel />);
    expect(
      await screen.findByText('More than one packet matches this page. Pick one:'),
    ).toBeInTheDocument();
    expect(
      screen.getByRole('button', {
        name: 'Use packet #15 (Example Research Institute: Senior Data Analyst (Remote))',
      }),
    ).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole('button', {
        name: 'Use packet #12 (Example Research Institute: Senior Data Analyst)',
      }),
    );
    await waitFor(() =>
      expect(c.sent('TRACKER_PICK')).toEqual([[{ type: 'TRACKER_PICK', packetId: 12 }]]),
    );
    expect(
      await screen.findByText('Example Research Institute: Senior Data Analyst'),
    ).toBeInTheDocument();
  });

  it('packet card copy, sign-in line, no generic badge for greenhouse', async () => {
    setupChrome(() => lookup(view({ packet: { ...PACKET, account_email: 'p@example.com' } })));
    render(<TrackerPanel />);
    expect(
      await screen.findByText('Example Research Institute: Senior Data Analyst'),
    ).toBeInTheDocument();
    expect(screen.getByText('Packet #12 · ready · greenhouse')).toBeInTheDocument();
    expect(screen.getByText('Sign in with p@example.com')).toBeInTheDocument();
    expect(screen.queryByText('generic fill: check every field')).not.toBeInTheDocument();
  });

  it('generic badge for google packet', async () => {
    setupChrome(() => lookup(view({ packet: { ...PACKET, ats: 'google', generic: true } })));
    render(<TrackerPanel />);
    expect(await screen.findByText('generic fill: check every field')).toBeInTheDocument();
  });

  it('after a fill: "Fill these yourself" lists unmatched labels, hidden ones included', async () => {
    const c = setupChrome(() => lookup(view()));
    render(<TrackerPanel />);
    await screen.findByText('Example Research Institute: Senior Data Analyst');
    c.push({
      type: 'TRACKER_STATE',
      tabId: 5,
      view: view({
        state: 'filled',
        reportSaved: true,
        unmatched: [
          { label: 'Why Example Research Institute?', category: null, reason: 'no-value' },
          { label: 'Secret field', category: null, reason: 'hidden' },
        ],
      }),
    });
    expect(screen.getByText('Fill these yourself')).toBeInTheDocument();
    expect(screen.getByText('Why Example Research Institute?')).toBeInTheDocument();
    expect(screen.getByText(/Secret field/)).toBeInTheDocument();
    expect(screen.getByText('EEO questions are always yours to answer.')).toBeInTheDocument();
  });

  it('a push for another tab is ignored', async () => {
    const c = setupChrome(() => lookup(view()));
    render(<TrackerPanel />);
    await screen.findByText('Example Research Institute: Senior Data Analyst');
    c.push({
      type: 'TRACKER_STATE',
      tabId: 99,
      view: { state: 'blocked', message: 'other tab', unmatched: [], submitHint: false },
    });
    expect(screen.queryByText('other tab')).not.toBeInTheDocument();
  });

  it('submit asks for confirmation; cancel sends nothing; confirm sends TRACKER_SUBMITTED once', async () => {
    const c = setupChrome((m) =>
      m.type === 'TRACKER_SUBMITTED'
        ? { ok: true, message: 'Logged as submitted (application #7).', applicationId: 7 }
        : lookup(view({ state: 'filled' })),
    );
    render(<TrackerPanel />);
    fireEvent.click(await screen.findByRole('button', { name: 'I submitted this' }));
    expect(
      screen.getByText(
        "Only press this after you clicked Submit on the employer's form. This logs packet #12 as submitted in the tracker.",
      ),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(c.sent('TRACKER_SUBMITTED')).toEqual([]);

    fireEvent.click(screen.getByRole('button', { name: 'I submitted this' }));
    const confirm = screen.getByRole('button', { name: 'Yes, log it as submitted' });
    fireEvent.click(confirm);
    fireEvent.click(confirm);
    expect(await screen.findByText('Logged as submitted (application #7).')).toBeInTheDocument();
    expect(c.sent('TRACKER_SUBMITTED')).toEqual([[{ type: 'TRACKER_SUBMITTED', packetId: 12 }]]);
    expect(screen.queryByRole('button', { name: 'I submitted this' })).not.toBeInTheDocument();
  });

  it('a refused submit shows the reason and keeps the button', async () => {
    setupChrome((m) =>
      m.type === 'TRACKER_SUBMITTED'
        ? { ok: false, message: 'Not logged as submitted: frozen resume changed on disk' }
        : lookup(view({ state: 'filled' })),
    );
    render(<TrackerPanel />);
    fireEvent.click(await screen.findByRole('button', { name: 'I submitted this' }));
    fireEvent.click(screen.getByRole('button', { name: 'Yes, log it as submitted' }));
    expect(await screen.findByText(/frozen resume changed on disk/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'I submitted this' })).toBeInTheDocument();
  });

  it('submit hint emphasizes the button', async () => {
    const c = setupChrome(() => lookup(view({ state: 'filled' })));
    render(<TrackerPanel />);
    const button = await screen.findByRole('button', { name: 'I submitted this' });
    expect(button).toHaveAttribute('data-variant', 'outline');
    expect(screen.queryByText('Looks like the form was sent.')).not.toBeInTheDocument();
    c.push({ type: 'TRACKER_SUBMIT_HINT', tabId: 5 });
    expect(screen.getByRole('button', { name: 'I submitted this' })).toHaveAttribute(
      'data-variant',
      'default',
    );
    expect(screen.getByText('Looks like the form was sent.')).toBeInTheDocument();
    expect(c.sent('TRACKER_SUBMITTED')).toEqual([]);
  });

  it('refreshes when the active tab changes and when tracker mode changes', async () => {
    const c = setupChrome(() => lookup(view()));
    render(<TrackerPanel />);
    await screen.findByText('Example Research Institute: Senior Data Analyst');
    act(() => c.activated.forEach((fn) => fn()));
    await waitFor(() => expect(c.sent('TRACKER_LOOKUP')).toHaveLength(2));
    c.push({ type: 'TRACKER_MODE', mode: 'off' });
    await waitFor(() => expect(c.sent('TRACKER_LOOKUP')).toHaveLength(3));
  });

  it('a tracker that sends no answer at all renders nothing', async () => {
    setupChrome(() => undefined);
    const { container } = render(<TrackerPanel />);
    await waitFor(() => expect(container).toBeEmptyDOMElement());
  });

  it('a URL change in another tab does not re-lookup; one in the current tab does', async () => {
    const c = setupChrome(() => lookup(view({ state: 'filled' })));
    render(<TrackerPanel />);
    await screen.findByText('Example Research Institute: Senior Data Analyst');
    act(() => c.updated.forEach((fn) => fn(99, { url: 'https://other.example/' })));
    act(() => c.updated.forEach((fn) => fn(5, { title: 'x' } as { url?: string })));
    expect(c.sent('TRACKER_LOOKUP')).toHaveLength(1);
    act(() => c.updated.forEach((fn) => fn(5, { url: 'https://jobs.lever.co/acme/1/thanks' })));
    await waitFor(() => expect(c.sent('TRACKER_LOOKUP')).toHaveLength(2));
  });

  it('on a confirmation page the record keeps the card, the button and the hint', async () => {
    let n = 0;
    const c = setupChrome(() =>
      ++n === 1
        ? lookup(view({ state: 'filled' }))
        : lookup(view({ state: 'filled', submitHint: true })),
    );
    render(<TrackerPanel />);
    await screen.findByRole('button', { name: 'I submitted this' });
    act(() => c.updated.forEach((fn) => fn(5, { url: 'https://jobs.lever.co/acme/1/thanks' })));
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'I submitted this' })).toHaveAttribute(
        'data-variant',
        'default',
      ),
    );
    expect(screen.getByText('Example Research Institute: Senior Data Analyst')).toBeInTheDocument();
    expect(screen.getByText('Looks like the form was sent.')).toBeInTheDocument();
    expect(screen.queryByText(/Pick one/)).not.toBeInTheDocument();
  });

  it('a lost FILL reply says so and claims no leftovers', async () => {
    const lost =
      'Fill was sent but the page did not report back; check every field and fill blanks yourself';
    setupChrome(() => lookup(view({ state: 'filled', replyLost: true, message: lost })));
    render(<TrackerPanel />);
    expect(await screen.findByText(lost)).toBeInTheDocument();
    expect(screen.queryByText('Nothing was left over.')).not.toBeInTheDocument();
    expect(screen.queryByText('Fill these yourself')).not.toBeInTheDocument();
    expect(screen.getByText('EEO questions are always yours to answer.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'I submitted this' })).toBeInTheDocument();
  });
});
