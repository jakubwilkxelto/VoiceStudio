// XELTO fork N2: Voice Isolator, the speech of a recording without music and noise.
//
// Backend: backend/xelto/voice_isolator.py (Demucs, the model Dubbing separates
// with). The result comes back as a file and is not kept on the server, so it
// lives in this page until the next recording or until it is saved.
import { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { DownloadIcon, EarIcon } from 'lucide-react';
import { toast } from 'sonner';
import { PipelineFailure } from '@/components/pipeline-failure';
import { Button } from '@/components/ui/button';
import { WaveformPlayer } from '@/components/waveform-player';
import { apiFetch, apiJson, describeError } from '@/lib/api/client';
import { beginAppActivity } from '@/lib/app-activity';
import { revokeObjectUrl } from '@/lib/audio/object-url';
import { saveLocalFile } from '@/lib/local-export';
import { isXeltoBatchMedia, XELTO_MEDIA_ACCEPT } from './batch-job-info';
import { useXt } from './i18n';

interface IsolationStatus {
  available: boolean;
  model_ready: boolean;
  can_download: boolean;
  max_seconds: number;
}
const STATUS = ['xelto-isolation'] as const;
type Format = 'wav' | 'mp3';

function useObjectUrl(blob: Blob | null): string {
  const [url, setUrl] = useState('');
  useEffect(() => {
    const next = blob ? URL.createObjectURL(blob) : '';
    setUrl(next);
    return () => {
      if (next) revokeObjectUrl(next);
    };
  }, [blob]);
  return url;
}

export function VoiceIsolator() {
  const { t } = useTranslation();
  const xt = useXt();
  const client = useQueryClient();
  const status = useQuery({
    queryKey: STATUS,
    queryFn: ({ signal }) => apiJson<IsolationStatus>('/audio-isolation/status', { signal }),
  });
  const info = status.data;
  const [file, setFile] = useState<File | null>(null);
  const [format, setFormat] = useState<Format>('wav');
  const [result, setResult] = useState<{ blob: Blob; name: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const request = useRef<AbortController | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const sourceUrl = useObjectUrl(file);
  const resultUrl = useObjectUrl(result?.blob ?? null);
  useEffect(() => () => request.current?.abort(), []);

  const choose = (next?: File) => {
    if (!next || busy) return;
    if (!isXeltoBatchMedia(next)) {
      setError(t('clone.unsupported_audio'));
      return;
    }
    setError('');
    setResult(null);
    setFile(next);
  };
  const needsModel = Boolean(info?.available && !info.model_ready);
  const blocked = !info?.available || (needsModel && !info.can_download);
  const run = async () => {
    if (!file || blocked || request.current) return;
    const controller = new AbortController();
    request.current = controller;
    const finish = beginAppActivity('synthesis');
    setBusy(true);
    setError('');
    setResult(null);
    try {
      const body = new FormData();
      body.append('audio', file);
      body.append('format', format);
      if (needsModel) body.append('download_model', 'true');
      const response = await apiFetch('/audio-isolation', { method: 'POST', body, signal: controller.signal });
      const blob = await response.blob();
      if (!controller.signal.aborted)
        setResult({ blob, name: `${file.name.replace(/\.[^.]+$/, '')}_voice.${format}` });
    } catch (cause) {
      if (!controller.signal.aborted) setError(describeError(cause));
    } finally {
      finish();
      if (request.current === controller) request.current = null;
      setBusy(false);
      if (needsModel) void client.invalidateQueries({ queryKey: STATUS });
    }
  };
  const save = async () => {
    if (!result) return;
    try {
      await saveLocalFile(result.blob, result.name);
    } catch (cause) {
      toast.error(t('clone.download_failed', { message: describeError(cause) }));
    }
  };

  return (
    <div className="mx-auto w-full max-w-3xl space-y-6">
      <div>
        <h2 className="text-lg font-semibold">{xt('upstream_nav_new.voice_isolator')}</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          {xt('isolator.hint', { minutes: Math.floor((info?.max_seconds ?? 1800) / 60) })}
        </p>
      </div>
      {status.isError && (
        <PipelineFailure
          fallback={describeError(status.error)}
          action={
            <Button variant="outline" size="sm" onClick={() => void status.refetch()}>
              {t('common.retry')}
            </Button>
          }
        />
      )}
      {info && (!info.available || needsModel) && (
        <p role="status" className="text-sm text-muted-foreground">
          {xt(
            !info.available
              ? 'isolator.unavailable'
              : info.can_download
                ? 'isolator.model_needed'
                : 'isolator.ask_admin',
          )}
        </p>
      )}
      <section className="space-y-3" aria-label={t('convert.source_kicker')}>
        <input
          ref={input}
          type="file"
          accept={XELTO_MEDIA_ACCEPT}
          className="sr-only"
          aria-label={t('convert.source_kicker')}
          disabled={busy}
          onChange={(event) => {
            choose(event.target.files?.[0]);
            event.target.value = '';
          }}
        />
        <Button
          variant="outline"
          className="h-auto min-h-20 w-full whitespace-normal border-dashed p-4"
          disabled={busy}
          onClick={() => input.current?.click()}
          onDragOver={(event) => event.preventDefault()}
          onDrop={(event) => {
            event.preventDefault();
            choose(event.dataTransfer.files[0]);
          }}
        >
          {file?.name ?? xt('isolator.drop')}
        </Button>
        {sourceUrl && file && !/\.(mkv|mov|mp4|webm)$/i.test(file.name) && (
          <WaveformPlayer src={sourceUrl} source="isolator-source" height={36} />
        )}
      </section>
      <div className="flex flex-wrap items-center gap-2">
        <div role="group" aria-label={t('clone.download_format')} className="flex gap-1">
          {(['wav', 'mp3'] as const).map((value) => (
            <Button
              key={value}
              size="sm"
              variant={format === value ? 'secondary' : 'ghost'}
              aria-pressed={format === value}
              disabled={busy}
              onClick={() => setFormat(value)}
            >
              {value.toUpperCase()}
            </Button>
          ))}
        </div>
        <Button className="min-w-48" disabled={!file || blocked || busy} aria-busy={busy} onClick={() => void run()}>
          <EarIcon />
          {xt(busy ? 'isolator.running' : needsModel ? 'isolator.download_and_run' : 'isolator.run')}
        </Button>
        {busy && (
          <Button variant="ghost" onClick={() => request.current?.abort()}>
            {t('common.cancel')}
          </Button>
        )}
      </div>
      {error && <PipelineFailure fallback={error} onDismiss={() => setError('')} />}
      {result && resultUrl && (
        <section className="space-y-3 border-t pt-4" aria-label={xt('isolator.result')}>
          <div className="flex items-center justify-between gap-3">
            <h3 className="text-sm font-medium">{xt('isolator.result')}</h3>
            <Button variant="ghost" size="sm" onClick={() => void save()}>
              <DownloadIcon />
              {t('clone.download')}
            </Button>
          </div>
          <WaveformPlayer src={resultUrl} source="isolator-result" height={40} />
        </section>
      )}
    </div>
  );
}
