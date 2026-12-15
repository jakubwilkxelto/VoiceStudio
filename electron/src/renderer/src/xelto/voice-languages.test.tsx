import '@/i18n';
import i18next from 'i18next';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { XELTO_LOCALES, XELTO_NS } from './i18n';

const mock = vi.hoisted(() => ({ apiJson: vi.fn() }));
vi.mock('@/lib/api/client', async (original) => ({
  ...(await original<object>()),
  apiJson: mock.apiJson,
}));
vi.mock('@/features/clone/language-picker', () => ({
  LanguagePicker: ({ value, onValueChange }: { value?: string; onValueChange?: (v: string) => void }) => (
    <select aria-label="language" value={value} onChange={(event) => onValueChange?.(event.target.value)}>
      <option value="">—</option>
      <option value="Czech">Czech</option>
    </select>
  ),
}));
vi.mock('@/components/audio-preview-button', () => ({
  AudioPreviewButton: ({ src }: { src: string }) => <span data-testid="preview">{src}</span>,
}));

import { XeltoVoiceLanguages } from './voice-languages';

beforeAll(async () => {
  await i18next.changeLanguage('en');
  i18next.addResourceBundle('en', XELTO_NS, XELTO_LOCALES.en, true, true);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const variants = [
  { language: 'cs', ref_text: 'Dobrý den', created_at: 1, audio_url: '/profiles/p1/variants/cs/audio?v=x' },
];

function renderSection() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <XeltoVoiceLanguages profileId="p1" baseLanguage="Polish" />
    </QueryClientProvider>,
  );
}

describe('V3: languages of a voice', () => {
  it('lists recordings per language and removes one', async () => {
    mock.apiJson.mockImplementation((path: string, init?: RequestInit) =>
      Promise.resolve(init?.method === 'DELETE' ? { deleted: 'cs' } : path === '/profiles/p1/variants' ? variants : {}),
    );
    renderSection();
    expect(screen.getByText(/default language: Polish/)).toBeInTheDocument();
    expect(await screen.findByText('Dobrý den')).toBeInTheDocument();
    expect(screen.getByTestId('preview').textContent).toContain('/profiles/p1/variants/cs/audio');
    fireEvent.click(screen.getByRole('button', { name: 'Remove the cs recording' }));
    await waitFor(() =>
      expect(mock.apiJson).toHaveBeenCalledWith('/profiles/p1/variants/cs', { method: 'DELETE' }),
    );
  });

  it('uploads a recording for the chosen language', async () => {
    mock.apiJson.mockImplementation((_path: string, init?: RequestInit) =>
      Promise.resolve(init?.method === 'POST' ? variants[0] : []),
    );
    renderSection();
    const add = screen.getByRole('button', { name: /Add recording/ });
    expect(add).toBeDisabled();
    fireEvent.change(screen.getByLabelText('language'), { target: { value: 'Czech' } });
    expect(add).toBeEnabled();
    const input = document.querySelector('input[type=file]') as HTMLInputElement;
    const file = new File([new Uint8Array(2000)], 'cs.wav', { type: 'audio/wav' });
    fireEvent.change(input, { target: { files: [file] } });
    await waitFor(() => expect(mock.apiJson).toHaveBeenCalledWith('/profiles/p1/variants', expect.anything()));
    const [, init] = mock.apiJson.mock.calls.find(([, i]) => i?.method === 'POST')!;
    const body = init.body as FormData;
    expect(body.get('language')).toBe('Czech');
    expect((body.get('ref_audio') as File).name).toBe('cs.wav');
  });
});
