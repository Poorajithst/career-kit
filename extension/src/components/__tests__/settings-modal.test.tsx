import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { SettingsModal } from '../settings-modal';

vi.mock('@/hooks/use-settings', () => ({
  useSettings: () => ({
    settings: {
      hideOverlay: false,
      overlayDismissMs: 8000,
      skipEeo: false,
      skipSalary: false,
      saveApplications: true,
      mlDisabled: false,
      verboseLogging: false,
    },
    update: vi.fn(),
    reset: vi.fn(),
  }),
}));

const TOKEN = 'Ab9_-'.repeat(8) + 'xyz';

describe('SettingsModal', () => {
  const storage: Record<string, unknown> = {};
  // Fork: the Tracker section talks to the service worker only (TRACKER_* messages).
  const sendMessage = vi.fn(async (m: { type: string }): Promise<unknown> => {
    if (m.type === 'TRACKER_MODE') return { mode: 'off' };
    if (m.type === 'TRACKER_TOKEN_SET') return { ok: true };
    if (m.type === 'TRACKER_TOKEN_CLEAR') return { ok: true };
    if (m.type === 'TRACKER_TEST') {
      return {
        ok: false,
        tokenAccepted: true,
        message: 'Token accepted. profile.yaml is not approved yet; nothing was filled.',
      };
    }
    return undefined;
  });

  beforeEach(() => {
    for (const key of Object.keys(storage)) delete storage[key];
    sendMessage.mockClear();
    Object.assign(storage, {
      mira_fill_feedback: [
        {
          fieldLabel: 'Email',
          status: 'failed',
          pageUrl: 'https://example.com/apply',
          timestamp: '2026-05-19T12:00:00.000Z',
        },
      ],
    });
    vi.stubGlobal('chrome', {
      ...((globalThis as unknown as { chrome?: typeof chrome }).chrome ?? {}),
      runtime: {
        getManifest: () => ({ version: '0.3.0' }),
        sendMessage,
      },
      storage: {
        local: {
          get: vi.fn(async (key: string) => ({ [key]: storage[key] })),
        },
      },
    });
  });

  it('renders the version line in the header', () => {
    render(<SettingsModal open={true} onClose={vi.fn()} />);
    expect(screen.getByText(/^v0\.3\.0$/i)).toBeInTheDocument();
  });

  it('does not render the modal when closed', () => {
    render(<SettingsModal open={false} onClose={vi.fn()} />);
    expect(screen.queryByText(/^v0\.3\.0$/i)).not.toBeInTheDocument();
  });

  it('renders the local feedback copy action', () => {
    render(<SettingsModal open={true} onClose={vi.fn()} />);

    expect(screen.getByText('Copy local feedback')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /copy local feedback/i })).toBeInTheDocument();
  });

  it('ends with an About row that credits upstream Mira and links to it', () => {
    render(<SettingsModal open={true} onClose={vi.fn()} />);
    expect(
      screen.getByText(
        'PURA, a fork of Mira by Hyunwoo Kim (MIT licence), modified for career-kit.',
      ),
    ).toBeInTheDocument();
    const link = screen.getByRole('link', { name: 'Mira on GitHub' });
    expect(link).toHaveAttribute('href', 'https://github.com/hyunwoo312/mira');
    expect(link).toHaveAttribute('target', '_blank');
    const headings = screen.getAllByRole('heading', { level: 4 }).map((h) => h.textContent);
    expect(headings.at(-1)).toBe('About');
  });

  describe('Tracker section', () => {
    const tokenInput = () => screen.getByLabelText('Tracker token') as HTMLInputElement;
    const sent = (type: string) => sendMessage.mock.calls.filter(([m]) => m.type === type);

    it('says where the token is and how to see it', () => {
      render(<SettingsModal open={true} onClose={vi.fn()} />);
      expect(
        screen.getByText(
          'Paste the token from me/.autofill_token. To see it, run python3 engine/ct.py autofill-token --show in your own terminal.',
        ),
      ).toBeInTheDocument();
    });

    it('token field is a password input; save trims and stores via the service worker; token not rendered after save', async () => {
      const log = vi.spyOn(console, 'log');
      const { container } = render(<SettingsModal open={true} onClose={vi.fn()} />);
      const input = tokenInput();
      expect(input).toHaveAttribute('type', 'password');
      expect(input).toHaveAttribute('autocomplete', 'off');
      fireEvent.change(input, { target: { value: `  ${TOKEN}  ` } });
      fireEvent.click(screen.getByRole('button', { name: 'Save token' }));
      await waitFor(() =>
        expect(sent('TRACKER_TOKEN_SET')).toEqual([[{ type: 'TRACKER_TOKEN_SET', token: TOKEN }]]),
      );
      expect(await screen.findByText('Token saved')).toBeInTheDocument();
      expect(tokenInput().value).toBe('');
      expect(document.body.innerHTML).not.toContain(TOKEN);
      expect(container.innerHTML).not.toContain(TOKEN);
      expect(JSON.stringify(log.mock.calls)).not.toContain(TOKEN);
      log.mockRestore();
    });

    it('a refused token shows the reason and is cleared from the field', async () => {
      sendMessage.mockImplementationOnce(async () => ({ mode: 'off' }));
      sendMessage.mockImplementationOnce(async () => ({
        ok: false,
        message: 'That does not look like a tracker token.',
      }));
      render(<SettingsModal open={true} onClose={vi.fn()} />);
      fireEvent.change(tokenInput(), { target: { value: 'short-secret' } });
      fireEvent.click(screen.getByRole('button', { name: 'Save token' }));
      expect(
        await screen.findByText('That does not look like a tracker token.'),
      ).toBeInTheDocument();
      expect(tokenInput().value).toBe('');
      expect(document.body.innerHTML).not.toContain('short-secret');
    });

    it('shows "Token saved" for a stored token and never reads it back', async () => {
      sendMessage.mockImplementationOnce(async () => ({ mode: 'on' }));
      render(<SettingsModal open={true} onClose={vi.fn()} />);
      expect(await screen.findByText('Token saved')).toBeInTheDocument();
      expect(tokenInput().value).toBe('');
    });

    it('test connection calls TRACKER_TEST and shows its words', async () => {
      render(<SettingsModal open={true} onClose={vi.fn()} />);
      fireEvent.click(screen.getByRole('button', { name: 'Test connection' }));
      expect(
        await screen.findByText(
          'Token accepted. profile.yaml is not approved yet; nothing was filled.',
        ),
      ).toBeInTheDocument();
      expect(sent('TRACKER_TEST')).toHaveLength(1);
    });

    it('clear sends TRACKER_TOKEN_CLEAR', async () => {
      sendMessage.mockImplementationOnce(async () => ({ mode: 'on' }));
      render(<SettingsModal open={true} onClose={vi.fn()} />);
      await screen.findByText('Token saved');
      const section = screen
        .getByLabelText('Tracker token')
        .closest('[data-tracker-settings]') as HTMLElement;
      fireEvent.click(within(section).getByRole('button', { name: 'Clear token' }));
      await waitFor(() => expect(sent('TRACKER_TOKEN_CLEAR')).toHaveLength(1));
      expect(await screen.findByText('Token cleared')).toBeInTheDocument();
    });
  });
});
