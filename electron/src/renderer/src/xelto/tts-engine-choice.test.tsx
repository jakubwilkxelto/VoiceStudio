import '@/i18n';
import i18next from 'i18next';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, renderHook, screen } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, beforeAll, describe, expect, it } from 'vitest';
import type { EngineBackend, EnginesResponse } from '@/lib/api/types';
import { queryKeys } from '@/lib/query';
import { XELTO_LOCALES, XELTO_NS } from './i18n';
import {
  resetXeltoEngineChoiceForTests,
  setXeltoEngineChoice,
  useXeltoEnginesView,
  useXeltoTtsScope,
  withEngineChoice,
  xeltoPinnedEngine,
  xeltoSliderApplies,
} from './tts-engine-choice';
import { XeltoTtsEnginePicker, engineCapabilities } from './tts-engine-picker';
import { useXeltoNavLabel } from './nav-hints';

beforeAll(async () => {
  await i18next.changeLanguage('en');
  i18next.addResourceBundle('en', XELTO_NS, XELTO_LOCALES.en, true, true);
});

afterEach(() => {
  resetXeltoEngineChoiceForTests();
  localStorage.clear();
});

const backend = (id: string, extra: Partial<EngineBackend> = {}): EngineBackend => ({
  id,
  display_name: id,
  available: true,
  reason: null,
  ...extra,
});

const engines: EnginesResponse = {
  tts: {
    active: 'omnivoice',
    active_model: 'k2-fsa/OmniVoice',
    backends: [
      backend('omnivoice', { display_name: 'OmniVoice', supports_voice_design: true }),
      backend('wilga', {
        display_name: 'Wilga',
        supports_cloning: false,
        preset_voices: ['dorota', 'tomasz'],
        supported_language_names: ['polish', 'english'],
      }),
      backend('indextts2', { available: false, reason: 'not installed' }),
    ],
  },
  asr: { active: null, backends: [] },
  llm: { active: null, backends: [] },
};

describe('V1: engine choice on the TTS screen', () => {
  it('makes the picked runnable engine the active one and drops the Settings model', () => {
    const view = withEngineChoice(engines, 'wilga')!;
    expect(view.tts.active).toBe('wilga');
    expect(view.tts.active_model).toBeNull();
    expect(engines.tts.active).toBe('omnivoice');
  });

  it('keeps Settings for no choice, an unknown engine or one that cannot run', () => {
    expect(withEngineChoice(engines, null)).toBe(engines);
    expect(withEngineChoice(engines, 'missing')).toBe(engines);
    expect(withEngineChoice(engines, 'indextts2')).toBe(engines);
  });

  it('applies only while the TTS screen is mounted', () => {
    setXeltoEngineChoice('wilga');
    const view = renderHook(() => useXeltoEnginesView(engines));
    expect(view.result.current?.tts.active).toBe('omnivoice');
    expect(xeltoPinnedEngine(engines)).toBeNull();

    const scope = renderHook(() => useXeltoTtsScope());
    expect(view.result.current?.tts.active).toBe('wilga');
    expect(xeltoPinnedEngine(engines)).toBe('wilga');

    scope.unmount();
    expect(view.result.current?.tts.active).toBe('omnivoice');
    expect(xeltoPinnedEngine(engines)).toBeNull();
  });

  it('remembers the choice across sessions', () => {
    setXeltoEngineChoice('wilga');
    expect(localStorage.getItem('xelto.ttsEngine')).toBe('wilga');
    setXeltoEngineChoice(null);
    expect(localStorage.getItem('xelto.ttsEngine')).toBeNull();
  });

  it('shows OmniVoice sampler sliders only for the OmniVoice family', () => {
    for (const key of ['tShift', 'posTemp', 'classTemp', 'layerPenalty']) {
      expect(xeltoSliderApplies(key, backend('omnivoice-gguf'))).toBe(true);
      expect(xeltoSliderApplies(key, backend('wilga'))).toBe(false);
      expect(xeltoSliderApplies(key, backend('voxcpm2'))).toBe(false);
    }
    expect(xeltoSliderApplies('cfg', backend('voxcpm2'))).toBe(true);
    expect(xeltoSliderApplies('tShift', null)).toBe(true);
  });
});

describe('V1: engine picker', () => {
  const wrapper = (client: QueryClient) =>
    function Wrapper({ children }: { children: ReactNode }) {
      return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
    };

  it('summarises what an engine can do', () => {
    const xt = i18next.getFixedT('en', XELTO_NS);
    expect(engineCapabilities(engines.tts.backends[1], xt)).toBe('preset voices: 2 · languages: 2');
    expect(engineCapabilities(engines.tts.backends[0], xt)).toBe('clones · designs · many languages');
  });

  it('lists only runnable engines and follows Settings until one is picked', async () => {
    const client = new QueryClient();
    client.setQueryData(queryKeys.engines, engines);
    render(<XeltoTtsEnginePicker />, { wrapper: wrapper(client) });
    const button = screen.getByRole('button', { name: /Engine/ });
    expect(button).toHaveTextContent('OmniVoice');
    await act(async () => button.click());
    expect(screen.getByText('Settings (OmniVoice)')).toBeInTheDocument();
    expect(screen.getByText('Wilga')).toBeInTheDocument();
    expect(screen.getByText('preset voices: 2 · languages: 2')).toBeInTheDocument();
    expect(screen.queryByText(/indextts2/)).not.toBeInTheDocument();
    await act(async () => screen.getByText('Wilga').click());
    expect(localStorage.getItem('xelto.ttsEngine')).toBe('wilga');
  });

  it('hides itself when only one engine can run', () => {
    const client = new QueryClient();
    client.setQueryData(queryKeys.engines, {
      ...engines,
      tts: { ...engines.tts, backends: engines.tts.backends.slice(0, 1) },
    });
    const { container } = render(<XeltoTtsEnginePicker />, { wrapper: wrapper(client) });
    expect(container).toBeEmptyDOMElement();
  });
});

describe('V1: Text to Speech name', () => {
  it('renames Clone in the fork catalogs of every locale', () => {
    expect(renderHook(() => useXeltoNavLabel('/clone')).result.current).toBe('Text to Speech');
    expect(renderHook(() => useXeltoNavLabel('/design')).result.current).toBeUndefined();
    for (const [locale, catalog] of Object.entries(XELTO_LOCALES)) {
      const nav = catalog.nav as Record<string, string>;
      expect(nav.clone_label, locale).toBeTruthy();
    }
  });
});

describe('V1: engine names are not cut', () => {
  it('shows the full display name on the trigger, including the variant in brackets', () => {
    const client = new QueryClient();
    client.setQueryData(queryKeys.engines, {
      ...engines,
      tts: {
        ...engines.tts,
        active: 'omnivoice-gguf',
        backends: [backend('omnivoice-gguf', { display_name: 'OmniVoice (GGUF)' }), engines.tts.backends[1]],
      },
    });
    render(
      <QueryClientProvider client={client}>
        <XeltoTtsEnginePicker />
      </QueryClientProvider>,
    );
    expect(screen.getByRole('button', { name: /Engine/ })).toHaveTextContent('OmniVoice (GGUF)');
  });
});
