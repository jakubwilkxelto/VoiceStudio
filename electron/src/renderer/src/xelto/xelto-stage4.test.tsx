import '@/i18n';
import i18next from 'i18next';
import { render, screen } from '@testing-library/react';
import { beforeAll, describe, expect, it } from 'vitest';
import { XELTO_LOCALES, XELTO_NS } from './i18n';
import type { DubSession } from '@/features/dub/dub-session';
import type { TranslationEngine } from '@/features/settings/translation-settings';
import { XeltoTranslationOptions, estimateLlmCalls } from './translation-options';
import { XeltoEngineInstallProgress, xeltoWeightsLine } from './engine-install-progress';
import { xeltoGuideCompleted, xeltoGuideHint } from './guide-steps';
import { XeltoAutoFitHint, XeltoQualityHint, xeltoAutoFitInert, xeltoQualityHintKey } from './quality-hints';

beforeAll(async () => {
  await i18next.changeLanguage('en');
  i18next.addResourceBundle('en', XELTO_NS, XELTO_LOCALES.en, true, true);
});

const llm = { id: 'openai' };
const argos = { id: 'argos' };

describe('C4: quality hints', () => {
  it('has a fork string for every quality and translator kind', () => {
    for (const quality of ['fast', 'autofit', 'cinematic'])
      for (const provider of [llm, argos, undefined]) {
        const key = xeltoQualityHintKey(quality, provider)!;
        expect(i18next.exists(key, { ns: XELTO_NS }), key).toBe(true);
      }
    expect(xeltoQualityHintKey('agent', llm)).toBeNull();
  });

  it('skips the refine pass in the description when the translator is an LLM', () => {
    expect(xeltoQualityHintKey('cinematic', llm)).toBe('dub.quality_cinematic_llm_hint');
    expect(xeltoQualityHintKey('cinematic', argos)).toBe('dub.quality_cinematic_hint');
    render(<XeltoQualityHint quality="fast" provider={argos} />);
    expect(screen.getByText(/no fitting/)).toBeInTheDocument();
  });

  it('says overflow rescue does nothing where the backend ignores it', () => {
    expect(xeltoAutoFitInert({ timingStrategy: 'strict_slot' })).toBe(true);
    expect(xeltoAutoFitInert({})).toBe(true);
    expect(xeltoAutoFitInert({ timingStrategy: 'stretch_video' })).toBe(true);
    expect(xeltoAutoFitInert({ timingStrategy: 'concise' })).toBe(false);
    expect(xeltoAutoFitInert({ timingStrategy: 'smart_fit' })).toBe(false);
    // SRT-only projects switch to fixed windows with it under any strategy.
    expect(xeltoAutoFitInert({ timingStrategy: 'strict_slot', subtitleOnly: true })).toBe(false);
    render(<XeltoAutoFitHint session={{ timingStrategy: 'strict_slot' }} />);
    expect(screen.getByRole('status')).toHaveTextContent('It works with Concise and Smart Fit.');
  });
});

describe('C3: LLM call estimate', () => {
  const lines = 325;
  it('counts the LLM translator, its glossary and the reflect pass', () => {
    expect(estimateLlmCalls({ lines, provider: llm, quality: 'fast' })).toEqual({ base: 976, max: 976 });
    expect(estimateLlmCalls({ lines, provider: llm, quality: 'fast', reflect: false })).toEqual({
      base: 326,
      max: 326,
    });
    expect(
      estimateLlmCalls({ lines, provider: llm, quality: 'fast', reflect: false, autoGlossary: false }).base,
    ).toBe(325);
  });

  it('adds fitting and condense only to the upper bound', () => {
    expect(estimateLlmCalls({ lines, provider: llm, quality: 'cinematic' })).toEqual({
      base: 976,
      max: 976 + 3 * lines,
    });
    expect(estimateLlmCalls({ lines, provider: llm, quality: 'fast', condense: true }).max).toBe(976 + 2 * lines);
  });

  it('charges a non-LLM translator only for the LLM passes', () => {
    expect(estimateLlmCalls({ lines, provider: argos, quality: 'fast' })).toEqual({ base: 0, max: 0 });
    expect(estimateLlmCalls({ lines, provider: argos, quality: 'cinematic' })).toEqual({
      base: 2 * lines,
      max: 5 * lines,
    });
  });

  it('repeats per-line calls per target language and skips the agent', () => {
    expect(estimateLlmCalls({ lines: 10, targets: 2, provider: llm, quality: 'fast' }).base).toBe(62);
    expect(estimateLlmCalls({ lines, provider: llm, quality: 'agent' })).toEqual({ base: 0, max: 0 });
    expect(estimateLlmCalls({ lines: 0, provider: llm, quality: 'fast' })).toEqual({ base: 0, max: 0 });
  });
});

describe('C3: options in the translation panel', () => {
  const session = (quality: string) =>
    ({
      quality,
      target: 'English',
      multiTargets: [],
      reflectPass: false,
      segments: [
        { id: '1', text: '', text_original: 'Dzień dobry' },
        { id: '2', text: '', text_original: ' ' },
      ],
    }) as unknown as DubSession;

  it('shows the LLM switches with the session values and the estimate', () => {
    render(<XeltoTranslationOptions session={session('fast')} provider={llm as TranslationEngine} locked={false} />);
    expect(screen.getAllByRole('switch')).toHaveLength(3);
    expect(screen.getByRole('switch', { name: 'Reflect pass' })).not.toBeChecked();
    expect(screen.getByRole('switch', { name: 'Auto glossary' })).toBeChecked();
    expect(screen.getByText('About 2 LLM calls.')).toBeInTheDocument();
  });

  it('offers only shorter lines to other translators and steps aside for the agent', () => {
    const { rerender } = render(
      <XeltoTranslationOptions session={session('fast')} provider={argos as TranslationEngine} locked={false} />,
    );
    expect(screen.getAllByRole('switch')).toHaveLength(1);
    expect(document.querySelector('[data-slot="xelto-llm-calls"]')).toBeNull();
    rerender(<XeltoTranslationOptions session={session('agent')} provider={llm as TranslationEngine} locked={false} />);
    expect(screen.queryByRole('switch')).toBeNull();
  });
});

describe('B4: the narration script completes the Text step', () => {
  it('moves script readiness from Voice to Text', () => {
    expect(xeltoGuideCompleted([true, true, true, false, false], false)).toEqual([true, false, true, false, false]);
    expect(xeltoGuideCompleted([true, true, false, false, false], true)).toEqual([true, true, false, false, false]);
  });

  it('names the merge switch in the Text hint only', () => {
    const xt = ((key: string, options?: Record<string, unknown>) =>
      i18next.t(key, { ns: XELTO_NS, ...options })) as never;
    const t = i18next.t.bind(i18next) as never;
    expect(xeltoGuideHint('text', xt, t)).toContain('“Merge into sentences”');
    expect(xeltoGuideHint('voice', xt, t)).toBeNull();
  });
});

describe('D4: weight download progress', () => {
  const xt = ((key: string, options?: Record<string, unknown>) =>
    i18next.t(key, { ns: XELTO_NS, ...options })) as never;
  const progress = {
    bytes_done: 1.5 * 1024 ** 3,
    total_bytes: 3 * 1024 ** 3,
    pct: 0.5,
    files_done: 2,
    files_total: 5,
  };

  it('describes bytes and files, or bytes alone without a total', () => {
    expect(xeltoWeightsLine(progress, xt)).toBe('1.5 GB of 3.0 GB · 2 of 5 files');
    expect(
      xeltoWeightsLine({ bytes_done: 5 * 1024 ** 2, total_bytes: null, pct: null, files_done: null, files_total: null }, xt),
    ).toBe('5 MB downloaded');
  });

  it('shows a progress bar only while the install runs', () => {
    const { rerender } = render(<XeltoEngineInstallProgress running progress={progress} />);
    expect(screen.getByRole('progressbar', { name: 'Model weights download' })).toHaveAttribute('aria-valuenow', '50');
    expect(screen.getByText('50% · 1.5 GB of 3.0 GB · 2 of 5 files')).toBeInTheDocument();
    rerender(<XeltoEngineInstallProgress running={false} progress={progress} />);
    expect(screen.queryByRole('progressbar')).toBeNull();
    rerender(<XeltoEngineInstallProgress running progress={null} />);
    expect(screen.queryByRole('progressbar')).toBeNull();
  });
});
