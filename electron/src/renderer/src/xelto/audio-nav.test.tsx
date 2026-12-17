import '@/i18n';
import i18next from 'i18next';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';

const apiJson = vi.hoisted(() => vi.fn());
const apiFetch = vi.hoisted(() => vi.fn());
const saveLocalFile = vi.hoisted(() => vi.fn());
vi.mock('@/lib/api/client', async (original) => ({ ...(await original<object>()), apiJson, apiFetch }));
vi.mock('@/lib/local-export', () => ({ saveLocalFile }));
vi.mock('@/components/waveform-player', () => ({
  WaveformPlayer: ({ source }: { source: string }) => <div data-testid={source} />,
}));
vi.mock('@tanstack/react-router', async (original) => ({
  ...(await original<object>()),
  useNavigate: () => vi.fn(),
  useRouterState: ({ select }: any) => select({ location: { pathname: '/voice-isolator' } }),
  Link: ({ to, activeProps: _a, activeOptions: _b, children, ...props }: any) => (
    <a href={to} {...props}>
      {children}
    </a>
  ),
}));

import { WorkspaceNavigation } from '@/components/app-shell/workspace-menu';
import { ToolsPage } from '@/features/tools/tools-page';
import { XELTO_AUDIO_ROUTES } from './audio-nav';
import { XeltoUserContext, type XeltoUser } from './session';
import { VoiceIsolator } from './voice-isolator';

beforeAll(async () => {
  await i18next.changeLanguage('en');
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});
const wrap = (node: React.ReactNode, user: XeltoUser | null = null) =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <XeltoUserContext.Provider value={user}>{node}</XeltoUserContext.Provider>
    </QueryClientProvider>,
  );

describe('N1: menu', () => {
  it('groups the audio pages and opens on the current one', () => {
    render(<WorkspaceNavigation />);
    expect(screen.getByRole('button', { name: 'Audio' })).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('link', { name: 'Voice Isolator' })).toHaveAttribute('href', '/voice-isolator');
    expect(screen.getByRole('link', { name: 'Voice Changer' })).toHaveAttribute('href', '/voice-changer');
    expect(screen.getByRole('link', { name: 'Sound effects' })).toHaveAttribute('href', '/sound-effects');
  });

  it('calls the Stories group Studio and its page Script', () => {
    render(<WorkspaceNavigation />);
    fireEvent.click(screen.getByRole('button', { name: 'Studio' }));
    expect(screen.getByRole('link', { name: 'Script' })).toHaveAttribute('href', '/stories');
    expect(i18next.t('nav.stories')).toBe('Script');
  });

  it('renames in Polish after the language is loaded', async () => {
    await i18next.changeLanguage('pl');
    await waitFor(() => expect(i18next.t('nav.stories')).toBe('Scenariusz'));
    expect(i18next.t('nav.studio')).toBe('Studio');
    await i18next.changeLanguage('en');
  });

  it('registers a route for every entry', async () => {
    const { routeTree } = await import('@/routes');
    const paths = (routeTree.children as unknown as { options: { path?: string } }[]).map((route) => route.options.path);
    expect(paths).toEqual(expect.arrayContaining([...XELTO_AUDIO_ROUTES]));
  }, 60_000);

  it('leaves the technical tools in Tools, and hides Probe on a shared server', () => {
    wrap(<ToolsPage />);
    expect(screen.getByRole('button', { name: 'A/B Voice Comparison' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Probe file' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Convert' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Sound effects' })).toBeNull();
    cleanup();
    wrap(<ToolsPage />, { sub: 'a', is_admin: true } as XeltoUser);
    expect(screen.queryByRole('button', { name: 'Probe file' })).toBeNull();
  });
});

describe('N2: voice isolator', () => {
  const status = { available: true, model_ready: true, can_download: false, max_seconds: 1800 };
  const pick = (name = 'talk.mp3') =>
    fireEvent.change(screen.getByLabelText('Source clip', { selector: 'input' }), {
      target: { files: [new File(['x'], name)] },
    });

  it('separates the voice and saves the result under the recording name', async () => {
    apiJson.mockResolvedValue(status);
    apiFetch.mockResolvedValue({ blob: async () => new Blob(['voice']) });
    wrap(<VoiceIsolator />);
    pick();
    fireEvent.click(screen.getByRole('button', { name: 'MP3' }));
    const run = screen.getByRole('button', { name: 'Isolate voice' });
    await waitFor(() => expect(run).toBeEnabled());
    fireEvent.click(run);
    expect(await screen.findByTestId('isolator-result')).toBeInTheDocument();
    const body = apiFetch.mock.calls[0][1].body as FormData;
    expect([body.get('format'), body.get('download_model')]).toEqual(['mp3', null]);
    fireEvent.click(screen.getByRole('button', { name: 'Save as…' }));
    await waitFor(() => expect(saveLocalFile).toHaveBeenCalledWith(expect.any(Blob), 'talk_voice.mp3'));
  });

  it('asks the administrator for a missing model', async () => {
    apiJson.mockResolvedValue({ ...status, model_ready: false });
    wrap(<VoiceIsolator />);
    expect(await screen.findByText(/administrator has to download/)).toBeInTheDocument();
    pick();
    expect(screen.getByRole('button', { name: 'Download model and isolate voice' })).toBeDisabled();
  });

  it('downloads the model only with the click that says so', async () => {
    apiJson.mockResolvedValue({ ...status, model_ready: false, can_download: true });
    apiFetch.mockResolvedValue({ blob: async () => new Blob(['voice']) });
    wrap(<VoiceIsolator />);
    pick();
    fireEvent.click(await screen.findByRole('button', { name: 'Download model and isolate voice' }));
    await waitFor(() => expect(apiFetch).toHaveBeenCalled());
    expect((apiFetch.mock.calls[0][1].body as FormData).get('download_model')).toBe('true');
  });

  it('refuses other files', async () => {
    apiJson.mockResolvedValue(status);
    wrap(<VoiceIsolator />);
    pick('notes.pdf');
    expect(screen.queryByText('notes.pdf')).toBeNull();
  });
});
