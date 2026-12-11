import '@/i18n';
import i18next from 'i18next';
import { fireEvent, render, screen } from '@testing-library/react';
import { beforeAll, describe, expect, it, vi } from 'vitest';
import type { TranslationEngine } from '@/features/settings/translation-settings';
import { XELTO_LOCALES, XELTO_NS } from './i18n';

const moveResize = vi.hoisted(() => vi.fn());
vi.mock('@/features/dub/dub-session', async (original) => ({
  ...(await original<object>()),
  moveResizeDubSegment: moveResize,
}));

import { XeltoPlanIssues, SHOWN } from './plan-issues';
import { xeltoEngineDetail, xeltoLlmSetupText } from './llm-setup';
import { xeltoSpokenLabel } from './dub-source-language';
import { xeltoCloneUsable } from './use-in-clone';

beforeAll(async () => {
  await i18next.changeLanguage('en');
  i18next.addResourceBundle('en', XELTO_NS, XELTO_LOCALES.en, true, true);
});

const xt = ((key: string, options?: Record<string, unknown>) =>
  i18next.t(key, { ns: XELTO_NS, ...options })) as never;

describe('B2: plan issues', () => {
  const issue = {
    segment_id: 's323',
    code: 'dub_cue_beyond_media',
    cue: 323,
    start: 2020,
    end: 2024.2,
    media_duration: 2023.5726,
  };

  it('names the segment, its time and the reason, and jumps to it', () => {
    const onFix = vi.fn();
    render(<XeltoPlanIssues issues={[issue, { segment_id: 's12', code: 'dub_cue_overlap', cue: 12, overlaps_cue: 11 }]} onFix={onFix} />);
    expect(screen.getByText(/ends after the end of the recording/)).toBeTruthy();
    expect(screen.getByText(/overlaps segment 11/)).toBeTruthy();
    fireEvent.click(screen.getAllByRole('button', { name: /go to segment|dub\.issue_locate/i })[1]);
    expect(onFix).toHaveBeenCalledWith('s12');
  });

  it('trims an overshooting segment to the end of the recording', () => {
    render(<XeltoPlanIssues issues={[issue]} />);
    fireEvent.click(screen.getByRole('button', { name: 'Trim to the end' }));
    expect(moveResize).toHaveBeenCalledWith('s323', { start: 2020, end: 2023.5726 }, 'end');
  });

  it('lists a few and counts the rest', () => {
    const many = Array.from({ length: SHOWN + 3 }, (_, i) => ({ segment_id: `s${i}`, code: 'dub_cue_too_short', cue: i + 1 }));
    render(<XeltoPlanIssues issues={many} />);
    expect(screen.getByText('and 3 more')).toBeTruthy();
  });
});

describe('C1/C2: LLM setup', () => {
  const llm = (reason?: string): TranslationEngine =>
    ({ id: 'openai', display_name: 'LLM', category: 'llm', installed: true, ready: false, needs_key: false, pip_package: null, xelto_reason: reason }) as TranslationEngine;

  it('says which skill to turn on instead of "Not installed"', () => {
    expect(xeltoEngineDetail(llm('disabled'), xt)).toMatch(/Dub translation/);
    expect(xeltoEngineDetail(llm('no_provider'), xt)).toMatch(/provider/);
    expect(xeltoEngineDetail({ ...llm('disabled'), installed: false }, xt)).toBeUndefined();
    expect(xeltoEngineDetail({ ...llm('disabled'), ready: true }, xt)).toBeUndefined();
  });

  it('offers setup for the translator, then for the Agent', () => {
    expect(xeltoLlmSetupText([llm('disabled')], false, false, xt)).toMatch(/^LLM translator/);
    expect(xeltoLlmSetupText([{ ...llm(), ready: true }], false, false, xt)).toMatch(/^Agent needs/);
    expect(xeltoLlmSetupText([{ ...llm(), ready: true }], true, false, xt)).toBeUndefined();
    expect(xeltoLlmSetupText([{ ...llm(), ready: true }], false, true, xt)).toBeUndefined();
  });
});

describe('A4: spoken language label', () => {
  it('shows the detected language when left on Auto', () => {
    expect(xeltoSpokenLabel({ sourceLanguage: undefined, sourceLang: 'pl' }, 'Auto', xt)).toMatch(/^Auto \(detected: /);
    expect(xeltoSpokenLabel({ sourceLanguage: undefined, sourceLang: '' }, 'Auto', xt)).toBe('Auto');
    expect(xeltoSpokenLabel({ sourceLanguage: 'pl', sourceLang: 'en' }, 'Auto', xt)).not.toMatch(/Auto/);
  });
});

describe('E5: designed voices in Clone', () => {
  it('accepts design profiles and clone profiles with a clip', () => {
    expect(xeltoCloneUsable({ kind: 'design', ref_audio_path: null })).toBe(true);
    expect(xeltoCloneUsable({ kind: 'clone', ref_audio_path: 'a.wav' })).toBe(true);
    expect(xeltoCloneUsable({ kind: 'clone', ref_audio_path: null })).toBe(false);
  });
});
