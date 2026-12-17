import '@/i18n';
import i18next from 'i18next';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import type { BatchJob } from '@shared/api/batch-types';
import type { TranslationEngine } from '@/features/settings/translation-settings';

const apiJson = vi.hoisted(() => vi.fn());
const llm = vi.hoisted(() => ({ active: 'off' }));
vi.mock('@/lib/api/client', async (original) => ({ ...(await original<object>()), apiJson }));
vi.mock('@/hooks/use-engines', () => ({ useEngines: () => ({ data: { llm } }) }));

import { XeltoBatchJobNotes, XeltoBatchLanguageFix, isXeltoBatchMedia, xeltoBatchFilename } from './batch-job-info';
import { BATCH_DEFAULTS, XeltoBatchOptions, batchOptionsJson, useXeltoBatchOptions } from './batch-options';
import { XELTO_LOCALES, XELTO_NS } from './i18n';

beforeAll(async () => {
  await i18next.changeLanguage('en');
  i18next.addResourceBundle('en', XELTO_NS, XELTO_LOCALES.en, true, true);
});
afterEach(() => {
  cleanup();
  apiJson.mockReset();
  llm.active = 'off';
});

const job = (patch: object) =>
  ({ id: 'j1', status: 'failed', filename: 'talk.mp3', langs: ['en'], preserve_bg: true, created_at: 1, ...patch }) as BatchJob;

describe('batch files', () => {
  it('takes audio as well as video', () => {
    const file = (name: string, type = '') => new File(['x'], name, { type });
    expect([file('a.mp3'), file('a.wav', 'audio/wav'), file('a.mkv'), file('clip', 'video/mp4')].every(isXeltoBatchMedia)).toBe(true);
    expect(isXeltoBatchMedia(file('notes.pdf', 'application/pdf'))).toBe(false);
  });

  it('names the download after the file the job wrote', () => {
    expect(xeltoBatchFilename(job({ outputs: { en: '/data/j1/output_en.wav' } }), 'en')).toBe('talk_en.wav');
    expect(xeltoBatchFilename(job({ outputs: { en: 'C:\\data\\output_en.mp4' } }), 'en')).toBe('talk_en.mp4');
  });
});

describe('batch options', () => {
  const none = { translator: false, refine: false };
  const all = { translator: true, refine: true };

  it('sends nothing when nothing was chosen', () => {
    expect(batchOptionsJson(BATCH_DEFAULTS, ['en'], all)).toBeUndefined();
  });

  it('leaves out what needs an LLM when there is none', () => {
    const options = { ...BATCH_DEFAULTS, sourceLang: 'pl', quality: 'cinematic' as const, instructions: 'Formal' };
    expect(JSON.parse(batchOptionsJson(options, ['en'], none)!)).toEqual({ source_lang: 'pl' });
    expect(JSON.parse(batchOptionsJson(options, ['en'], all)!)).toEqual({
      source_lang: 'pl',
      quality: 'cinematic',
      instructions: 'Formal',
    });
  });

  it('drops empty terms and terms of languages no longer selected', () => {
    const glossary = [
      { source: ' kadź ', target: 'vat', lang: 'en' },
      { source: 'kadź', target: 'káď', lang: 'cs' },
      { source: 'XELTO', target: 'XELTO', lang: '' },
      { source: 'x', target: ' ', lang: '' },
    ];
    expect(JSON.parse(batchOptionsJson({ ...BATCH_DEFAULTS, glossary }, ['en'], all)!)).toEqual({
      glossary: [
        { source: 'kadź', target: 'vat', lang: 'en' },
        { source: 'XELTO', target: 'XELTO' },
      ],
    });
  });

  function Panel({ provider }: { provider?: TranslationEngine }) {
    const state = useXeltoBatchOptions();
    return (
      <>
        <XeltoBatchOptions state={state} langs={['English', 'Czech']} provider={provider} />
        <output>{state.request(['en', 'cs'], provider)}</output>
      </>
    );
  }

  it('says why the LLM qualities are off', () => {
    render(<Panel />);
    expect(screen.getByRole('button', { name: 'Cinematic' })).toBeDisabled();
    expect(screen.getByText(/need an LLM provider/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Add term' })).toBeNull();
  });

  it('collects quality, instructions and a glossary term', () => {
    llm.active = 'openai-compat';
    render(<Panel provider={{ id: 'argos', installed: true } as TranslationEngine} />);
    fireEvent.click(screen.getByRole('button', { name: 'Autofit' }));
    fireEvent.change(screen.getByRole('textbox', { name: 'Translation style prompt' }), { target: { value: 'Formal' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add term' }));
    fireEvent.change(screen.getByRole('textbox', { name: 'Source' }), { target: { value: 'kadź' } });
    fireEvent.change(screen.getByRole('textbox', { name: 'Target' }), { target: { value: 'káď' } });
    fireEvent.change(screen.getByRole('combobox'), { target: { value: 'cs' } });
    expect(JSON.parse(screen.getByRole('status').textContent!)).toEqual({
      quality: 'autofit',
      instructions: 'Formal',
      glossary: [{ source: 'kadź', target: 'káď', lang: 'cs' }],
    });
  });
});

describe('batch job card', () => {
  it('shows the spoken language and the lines to check', () => {
    render(<XeltoBatchJobNotes job={job({ source_lang: 'pl', warnings: ['Segment 3 is 2.0x faster'] })} />);
    expect(screen.getByText('Spoken language: Polish')).toBeInTheDocument();
    expect(screen.getByText('Lines to check: 1')).toBeInTheDocument();
  });

  it('sets the language of a stopped job and retries it', async () => {
    apiJson.mockResolvedValue({});
    render(
      <QueryClientProvider client={new QueryClient()}>
        <XeltoBatchLanguageFix job={job({ setup_required: { kind: 'source_language', detected: 'pl' } })} />
      </QueryClientProvider>,
    );
    fireEvent.click(screen.getByRole('button', { name: 'Set language and retry' }));
    await waitFor(() => expect(apiJson).toHaveBeenCalledTimes(2));
    expect(apiJson.mock.calls[0][0]).toBe('/batch/source-language/j1');
    expect(JSON.parse(apiJson.mock.calls[0][1].body)).toEqual({ language: 'pl' });
    expect(apiJson.mock.calls[1][0]).toBe('/batch/jobs/j1/retry');
  });
});
