import '@/i18n';
import i18next from 'i18next';
import { render, screen } from '@testing-library/react';
import { beforeAll, describe, expect, it } from 'vitest';
import { XELTO_LOCALES, XELTO_NS } from './i18n';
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
