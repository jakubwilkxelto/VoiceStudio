import '@/i18n';
import i18next from 'i18next';
import type { ReactNode } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import type { EngineBackend, EnginesResponse } from '@/lib/api/types';
import { XELTO_LOCALES, XELTO_NS } from '../i18n';

const mock = vi.hoisted(() => ({
  engines: undefined as unknown,
  generateClone: vi.fn(),
  apiJson: vi.fn(),
  success: vi.fn(),
  error: vi.fn(),
}));
vi.mock('@/hooks/use-engines', () => ({ useEngines: () => ({ data: mock.engines }) }));
vi.mock('@/lib/api/generate', () => ({ generateClone: mock.generateClone }));
vi.mock('@/lib/api/client', async (original) => ({ ...(await original<object>()), apiJson: mock.apiJson }));
vi.mock('sonner', () => ({ toast: { success: mock.success, error: mock.error } }));
vi.mock('@tanstack/react-router', () => ({
  Link: ({ to, children, className }: { to: string; children: ReactNode; className?: string }) => (
    <a href={to} className={className}>
      {children}
    </a>
  ),
  useNavigate: () => vi.fn(),
}));
vi.mock('@/components/waveform-player', () => ({
  WaveformPlayer: ({ src }: { src: string }) => <span data-testid="player">{src}</span>,
}));
vi.mock('@/features/clone/language-picker', () => ({ LanguagePicker: () => null }));
vi.mock('@/components/app-shell/workspace-header', () => ({
  WorkspaceHeader: ({ children }: { children: ReactNode }) => <header>{children}</header>,
}));

import {
  defaultDesignEngine,
  designEngines,
  fullDescription,
  instructFor,
  saveForm,
  toggleChip,
  variantInput,
} from './voice-design-model';
import { XeltoVoiceDesignPage, sampleKey } from './voice-design-page';

beforeAll(async () => {
  await i18next.changeLanguage('en');
  i18next.addResourceBundle('en', XELTO_NS, XELTO_LOCALES.en, true, true);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const backend = (id: string, extra: Partial<EngineBackend> = {}): EngineBackend => ({
  id,
  display_name: id,
  available: true,
  reason: null,
  ...extra,
});
const engines = (active: string): EnginesResponse => ({
  tts: {
    active,
    backends: [
      backend('omnivoice', { display_name: 'OmniVoice', supports_voice_design: true, instruct_vocabulary: 'tags' }),
      backend('voxcpm2', { display_name: 'VoxCPM2', supports_voice_design: true, instruct_vocabulary: 'freeform' }),
      backend('indextts2', { supports_voice_design: false }),
      backend('broken', { available: false, supports_voice_design: true }),
    ],
  },
  asr: { active: null, backends: [] },
  llm: { active: null, backends: [] },
});

describe('V4: design model', () => {
  it('offers only installed engines that design voices, starting with Settings’ engine', () => {
    expect(designEngines(engines('omnivoice')).map((e) => e.id)).toEqual(['omnivoice', 'voxcpm2']);
    expect(defaultDesignEngine(engines('voxcpm2'))).toBe('voxcpm2');
    expect(defaultDesignEngine(engines('indextts2'))).toBe('omnivoice');
  });

  it('builds the description from text and one chip per group', () => {
    expect(toggleChip(['female', 'warm'], 'male')).toEqual(['warm', 'male']);
    expect(toggleChip(['warm'], 'warm')).toEqual([]);
    expect(fullDescription('A narrator.', ['female', 'warm'])).toBe('A narrator, female, warm tone');
    expect(fullDescription('', [])).toBe('');
  });

  it('sends tags to a tag engine and the prose to a free-form one', () => {
    const attrs = { Gender: 'female' };
    expect(instructFor('freeform', 'a calm female voice', attrs)).toBe('a calm female voice');
    expect(instructFor('tags', 'a calm female voice', attrs)).toBe('female');
    const input = variantInput({
      engine: 'voxcpm2', vocabulary: 'freeform', description: 'calm', attrs: {}, language: 'Czech', text: 'Ahoj', seed: 7,
    });
    expect(input).toMatchObject({ engine: 'voxcpm2', seed: 7, language: 'Czech', instruct: 'calm', instructVocabulary: 'freeform' });
    expect(input.designRecipe).toEqual({ description: 'calm', picks: {} });
  });

  it('saves the variant seed, the recipe and the authoring engine', () => {
    const body = saveForm({ name: ' Anna ', engine: 'voxcpm2', description: 'calm', attrs: { Gender: 'female' }, language: 'Polish', seed: 42 });
    expect(body.get('name')).toBe('Anna');
    expect(body.get('kind')).toBe('design');
    expect(body.get('seed')).toBe('42');
    expect(body.get('engine')).toBe('voxcpm2');
    expect(JSON.parse(String(body.get('design_recipe')))).toEqual({ description: 'calm', picks: {} });
  });

  it('has sample lines for a few languages', () => {
    expect(sampleKey('Polish')).toBe('voice_design.sample_pl');
    expect(sampleKey('cs')).toBe('voice_design.sample_cs');
    expect(sampleKey('Dutch')).toBe('voice_design.sample_en');
  });
});

describe('V4: design page', () => {
  const renderPage = () =>
    render(
      <QueryClientProvider client={new QueryClient()}>
        <XeltoVoiceDesignPage />
      </QueryClientProvider>,
    );

  it('renders three variants on the chosen engine, then saves and locks the chosen one', async () => {
    mock.engines = engines('omnivoice');
    let n = 0;
    mock.generateClone.mockImplementation(async (input: { seed: number }) => {
      n += 1;
      return { blob: new Blob(), id: `h${n}`, audioPath: `take${n}.wav`, seed: input.seed };
    });
    mock.apiJson.mockImplementation(async (path: string) =>
      path === '/design/describe'
        ? { attrs: {}, matched: [], unmatched: [] }
        : path === '/profiles'
          ? { id: 'p9', name: 'Anna', kind: 'design' }
          : { id: 'p9', name: 'Anna', kind: 'design', locked_audio_path: 'p9_locked.wav' },
    );
    renderPage();
    fireEvent.change(screen.getByLabelText('Engine'), { target: { value: 'voxcpm2' } });
    fireEvent.change(screen.getByRole('textbox', { name: 'Describe the voice' }), { target: { value: 'A calm narrator' } });
    expect(screen.getByText('VoxCPM2 reads the description as written.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Generate 3 variants/ }));
    await waitFor(() => expect(screen.getAllByTestId('player')).toHaveLength(3));
    const inputs = mock.generateClone.mock.calls.map(([input]) => input);
    expect(new Set(inputs.map((input) => input.engine))).toEqual(new Set(['voxcpm2']));
    expect(new Set(inputs.map((input) => input.seed)).size).toBe(3);
    expect(inputs[0].instruct).toBe('A calm narrator');

    fireEvent.click(screen.getAllByRole('button', { name: 'Choose' })[1]);
    fireEvent.change(screen.getByLabelText('Voice name'), { target: { value: 'Anna' } });
    fireEvent.click(screen.getByRole('button', { name: /Save voice/ }));
    await waitFor(() => expect(mock.success).toHaveBeenCalled());
    const create = mock.apiJson.mock.calls.find(([path]) => path === '/profiles')!;
    expect((create[1].body as FormData).get('seed')).toBe(String(inputs[1].seed));
    const lock = mock.apiJson.mock.calls.find(([path]) => path === '/profiles/p9/lock')!;
    expect((lock[1].body as FormData).get('history_id')).toBe('h2');
  });

  it('points to Models when no engine can design', () => {
    mock.engines = { ...engines('indextts2'), tts: { active: 'indextts2', backends: [backend('indextts2', { supports_voice_design: false })] } };
    renderPage();
    expect(screen.getByText(/No installed engine can design/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Generate 3 variants/ })).toBeDisabled();
  });
});
