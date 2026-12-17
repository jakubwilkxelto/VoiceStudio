// XELTO fork B5: what a batch job can say and take beyond upstream's card.
//
// The backend (backend/xelto/batch_dub.py) stops a job whose spoken language is
// only a guess, records lines it had to rush, and accepts audio files. This shows
// those and offers the language choice next to the failure.
import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { RefreshCwIcon } from 'lucide-react';
import { PipelineFailure } from '@/components/pipeline-failure';
import { Button } from '@/components/ui/button';
import { LanguagePicker } from '@/features/clone/language-picker';
import { apiJson, describeError } from '@/lib/api/client';
import { languageTagName } from '@/lib/language-variants';
import type { BatchJob } from '@shared/api/batch-types';
import { LANG_CODES } from '@shared/utils/languages';
import { useXt } from './i18n';

/** Fields the fork's backend adds to a job; upstream's type does not list them. */
type XeltoJob = Omit<BatchJob, 'setup_required'> & {
  source_lang?: string | null;
  warnings?: string[];
  setup_required?: BatchJob['setup_required'] | { kind: 'source_language'; detected?: string | null };
};

const AUDIO_NAME = /\.(wav|mp3|m4a|aac|flac|ogg|opus|wma|aiff?|weba)$/i;
const VIDEO_NAME = /\.(mkv|mov|mp4|webm)$/i;
export const XELTO_MEDIA_ACCEPT = 'video/*,audio/*,.mkv,.mov,.webm,.wav,.mp3,.m4a,.flac,.ogg,.opus';

export function isXeltoBatchMedia(file: File): boolean {
  return /^(video|audio)\//.test(file.type) || VIDEO_NAME.test(file.name) || AUDIO_NAME.test(file.name);
}

/** The download's name, with the extension of the file the job really wrote. */
export function xeltoBatchFilename(job: Pick<BatchJob, 'filename' | 'outputs'>, lang: string): string {
  const extension = /\.[a-z0-9]+$/i.exec(job.outputs?.[lang] ?? '')?.[0] ?? '.mp4';
  return `${job.filename.replace(/\.[^.]+$/, '')}_${lang}${extension}`;
}

function labelOf(code: string): string {
  return LANG_CODES.find((item) => item.code === code)?.label ?? code;
}

/** The spoken language a job used, and the lines that need a listen. */
export function XeltoBatchJobNotes({ job }: { job: BatchJob }) {
  const { t, i18n } = useTranslation();
  const xt = useXt();
  const { source_lang: detected, warnings = [], setup_required: setup } = job as XeltoJob;
  // A job stopped over a guess must not show the guess as a fact.
  const source = setup?.kind === 'source_language' ? null : detected;
  if (!source && !warnings.length) return null;
  return (
    <div className="mt-3 space-y-2 text-xs text-muted-foreground">
      {source && (
        <p>
          {t('dub.source_language')}: {languageTagName(source, i18n.language)}
        </p>
      )}
      {warnings.length > 0 && (
        <details>
          <summary className="cursor-pointer text-warning">
            {xt('batch.warnings', { count: warnings.length })}
          </summary>
          <ul className="mt-1 list-disc space-y-1 ps-5">
            {warnings.map((warning, index) => (
              <li key={index} className="break-words">
                {warning}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

/** Choose the spoken language of a job that stopped without one, and run it again. */
export function XeltoBatchLanguageFix({ job }: { job: BatchJob }) {
  const setup = (job as XeltoJob).setup_required;
  return setup?.kind === 'source_language' ? (
    <LanguageFix id={job.id} detected={setup.detected ?? undefined} />
  ) : null;
}

function LanguageFix({ id, detected }: { id: string; detected?: string }) {
  const { t } = useTranslation();
  const xt = useXt();
  const client = useQueryClient();
  const [language, setLanguage] = useState(detected ? labelOf(detected) : '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const code = LANG_CODES.find((item) => item.label === language)?.code;
  const run = async () => {
    if (!code || busy) return;
    setBusy(true);
    setError('');
    try {
      await apiJson(`/batch/source-language/${encodeURIComponent(id)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ language: code }),
      });
      await apiJson(`/batch/jobs/${encodeURIComponent(id)}/retry`, { method: 'POST' });
      await client.invalidateQueries({ queryKey: ['batch-jobs'] });
    } catch (cause) {
      setError(describeError(cause));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="mt-3 space-y-2 text-xs">
      <p>{xt('batch.language_needed')}</p>
      <div className="flex flex-wrap items-center gap-2">
        <LanguagePicker
          ariaLabel={t('dub.source_language')}
          value={language || t('dub.source_language')}
          options={LANG_CODES.map((item) => item.label)}
          disabled={busy}
          onValueChange={setLanguage}
        />
        <Button size="sm" disabled={!code || busy} onClick={() => void run()}>
          <RefreshCwIcon />
          {xt('batch.language_retry')}
        </Button>
      </div>
      {error && <PipelineFailure fallback={error} onDismiss={() => setError('')} />}
    </div>
  );
}
