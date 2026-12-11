import '@/i18n';
import i18next from 'i18next';
import type { ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import type { EnginesResponse } from '@/lib/api/types';
import { XELTO_LOCALES, XELTO_NS } from './i18n';

const mock = vi.hoisted(() => ({
  engines: undefined as unknown,
  restricted: false,
  apiJson: vi.fn(),
  success: vi.fn(),
  error: vi.fn(),
  useInClone: vi.fn(() => ({ action: { label: 'Use in Clone' } })),
}));
vi.mock('@/hooks/use-engines', async (original) => ({
  ...(await original<object>()),
  useEngines: () => ({ data: mock.engines }),
}));
vi.mock('./session', async (original) => ({
  ...(await original<object>()),
  useXeltoRestricted: () => mock.restricted,
}));
vi.mock('@tanstack/react-router', () => ({
  Link: ({ to, children, className }: { to: string; children: ReactNode; className?: string }) => (
    <a href={to} className={className}>
      {children}
    </a>
  ),
}));
vi.mock('@/lib/api/client', async (original) => ({
  ...(await original<object>()),
  apiJson: mock.apiJson,
}));
vi.mock('sonner', () => ({ toast: { success: mock.success, error: mock.error } }));
vi.mock('./use-in-clone', async (original) => ({
  ...(await original<object>()),
  useXeltoUseInClone: () => mock.useInClone,
}));

import { XeltoCloneVoiceSources, xeltoPresetEngines } from './clone-voice-sources';
import { XeltoSaveSpeakerVoice, xeltoSpeakerProfilePath } from './save-speaker-voice';

beforeAll(async () => {
  await i18next.changeLanguage('en');
  i18next.addResourceBundle('en', XELTO_NS, XELTO_LOCALES.en, true, true);
});
beforeEach(() => {
  vi.clearAllMocks();
  mock.restricted = false;
});

const engines = (active: string) =>
  ({
    tts: {
      active,
      backends: [
        { id: 'omnivoice', display_name: 'OmniVoice', preset_voices: [] },
        { id: 'wilga', display_name: 'Wilga', preset_voices: ['dorota', 'marta', 'tomasz'] },
        { id: 'kittentts', display_name: 'KittenTTS', preset_voices: ['expr-voice-2-f'] },
      ],
    },
  }) as unknown as EnginesResponse;

const withClient = (node: ReactNode) => (
  <QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>
);

describe('E3: where a voice comes from', () => {
  it('lists engines with ready-made voices, the active one first', () => {
    expect(xeltoPresetEngines(engines('wilga'))).toEqual([
      { id: 'wilga', name: 'Wilga', voices: 3, active: true },
      { id: 'kittentts', name: 'KittenTTS', voices: 1, active: false },
    ]);
    expect(xeltoPresetEngines(undefined)).toEqual([]);
  });

  it('links Design, Dub and, without an active preset engine, Models', () => {
    mock.engines = engines('omnivoice');
    render(withClient(<XeltoCloneVoiceSources />));
    expect(screen.getByRole('link', { name: 'Design a voice' })).toHaveAttribute('href', '/design');
    expect(screen.getByRole('link', { name: 'Save a voice from a dub' })).toHaveAttribute('href', '/dub');
    expect(screen.getByText(/KittenTTS \(1\), Wilga \(3\)/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Models' })).toBeInTheDocument();
  });

  it('points at the active engine and hides Models from a restricted user', () => {
    mock.engines = engines('wilga');
    render(withClient(<XeltoCloneVoiceSources />));
    expect(screen.getByText(/Wilga is active/)).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Models' })).toBeNull();
  });

  it('renders nothing without a query client', () => {
    const { container } = render(<XeltoCloneVoiceSources />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe('E3: save a dub speaker as a voice', () => {
  it('posts the speaker and offers Use in Clone', async () => {
    mock.apiJson.mockResolvedValue({ id: 'p1', name: 'Anna', kind: 'clone' });
    render(withClient(<XeltoSaveSpeakerVoice jobId="job 1" speaker="Speaker 1" name="Anna" />));
    fireEvent.click(screen.getByRole('button', { name: "Save Anna's voice" }));
    await waitFor(() => expect(mock.success).toHaveBeenCalled());
    expect(mock.apiJson).toHaveBeenCalledWith(xeltoSpeakerProfilePath('job 1'), {
      method: 'POST',
      body: JSON.stringify({ speaker: 'Speaker 1', name: 'Anna' }),
    });
    expect(xeltoSpeakerProfilePath('job 1')).toBe('/dub/speaker-profile/job%201');
    expect(mock.success).toHaveBeenCalledWith('Saved the voice “Anna”.', {
      action: { label: 'Use in Clone' },
    });
  });

  it('says why saving failed', async () => {
    mock.apiJson.mockRejectedValue(new Error('This speaker has no voice extracted from the recording.'));
    render(withClient(<XeltoSaveSpeakerVoice jobId="j" speaker="Speaker 2" name="Speaker 2" />));
    fireEvent.click(screen.getByRole('button'));
    await waitFor(() => expect(mock.error).toHaveBeenCalled());
    expect(mock.error.mock.calls[0][0]).toBe("Couldn't save this speaker's voice.");
  });
});
