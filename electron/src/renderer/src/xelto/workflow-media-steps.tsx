// XELTO fork (G4): the Dubbing, Audiobook, Mix and Export workflow steps. They
// run only on the server (backend/xelto/workflows/media.py), like the HTTP and
// MCP steps; the editor's browser runtime refuses them, and the palette shows
// them only in multi-user mode. Upstream files reach this module through thin
// `XELTO:` hooks.
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { BookOpenIcon, ClapperboardIcon, DownloadIcon, FolderDownIcon, Music4Icon, UploadIcon, XIcon } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { useProfiles } from '@/hooks/use-profiles';
import { ApiError, apiFetch, apiJson, apiPath } from '@/lib/api/client';
import { LANGUAGES } from '@/lib/languages';
// Shared application controls are JavaScript, as in features/workflows/workflow-inputs.tsx.
// @ts-expect-error shared JSX component has no declaration file
import SearchableSelect from '@shared/components/SearchableSelect';
// @ts-expect-error shared JSX component has no declaration file
import VoiceSelector from '@shared/components/VoiceSelector';
import { useXt } from './i18n';
import { LANG_CODES } from '@shared/utils/languages';

export const XELTO_MEDIA_KINDS = ['dub', 'audiobook', 'mix', 'export'] as const;
export type XeltoMediaKind = (typeof XELTO_MEDIA_KINDS)[number];

export const XeltoDubIcon = ClapperboardIcon;
export const XeltoBookIcon = BookOpenIcon;
export const XeltoMixIcon = Music4Icon;
export const XeltoExportIcon = FolderDownIcon;

export interface XeltoDubConfig {
  language: string;
  voiceId?: string;
  preserveBackground?: boolean;
  provider?: string;
  /** Spoken language code; absent lets the recognizer decide (fork B5). */
  sourceLang?: string;
  /** Absent is "fast" (fork B5). */
  quality?: XeltoDubQuality;
}
const DUB_QUALITIES = ['fast', 'autofit', 'cinematic'] as const;
type XeltoDubQuality = (typeof DUB_QUALITIES)[number];
export interface XeltoBookConfig {
  format: 'mp3' | 'm4b';
  language?: string;
  voiceId?: string;
}
export interface XeltoMixConfig {
  assetId: string;
  name: string;
  gainDb: number;
  loop: boolean;
}
export interface XeltoExportConfig {
  name?: string;
}
export type XeltoMediaSettings = {
  dub?: XeltoDubConfig;
  book?: XeltoBookConfig;
  mix?: XeltoMixConfig;
  export?: XeltoExportConfig;
};
type MediaSettings = XeltoMediaSettings;
type MediaStep = MediaSettings & { kind: string };

// Mirror backend/xelto/workflows/media.py.
export const MIN_GAIN_DB = -40;
export const MAX_GAIN_DB = 0;
const DEFAULT_GAIN_DB = -18;
const MAX_EXPORT_NAME = 100;

function str(value: unknown, max: number): string {
  return typeof value === 'string' ? value.slice(0, max) : '';
}

function optional(value: unknown, max: number): string | undefined {
  return typeof value === 'string' && value ? value.slice(0, max) : undefined;
}

function record(value: unknown): Record<string, unknown> {
  return (value && typeof value === 'object' ? value : {}) as Record<string, unknown>;
}

/** Keeps the media steps' settings through the library parser (which drops unknown fields). */
export function xeltoParseMediaStep(step: Record<string, unknown>): MediaSettings {
  switch (step.kind) {
    case 'dub': {
      const raw = record(step.dub);
      return {
        dub: {
          language: str(raw.language, 100),
          voiceId: optional(raw.voiceId, 200),
          preserveBackground: raw.preserveBackground === true,
          provider: optional(raw.provider, 40),
          ...(LANG_CODES.some((item) => item.code === raw.sourceLang) && {
            sourceLang: raw.sourceLang as string,
          }),
          ...((raw.quality === 'autofit' || raw.quality === 'cinematic') && { quality: raw.quality }),
        },
      };
    }
    case 'audiobook': {
      const raw = record(step.book);
      return {
        book: {
          format: raw.format === 'm4b' ? 'm4b' : 'mp3',
          language: optional(raw.language, 100),
          voiceId: optional(raw.voiceId, 200),
        },
      };
    }
    case 'mix': {
      const raw = record(step.mix);
      const gain = Number(raw.gainDb);
      return {
        mix: {
          assetId: str(raw.assetId, 64),
          name: str(raw.name, 200),
          gainDb: Number.isFinite(gain) ? Math.min(MAX_GAIN_DB, Math.max(MIN_GAIN_DB, gain)) : DEFAULT_GAIN_DB,
          loop: raw.loop !== false,
        },
      };
    }
    case 'export':
      return { export: { name: optional(record(step.export).name, MAX_EXPORT_NAME) } };
    default:
      return {};
  }
}

/** What a run would refuse, so the canvas flags it first (backend `valid_media_step`). */
export function xeltoMediaIssue(step: MediaStep): XeltoMediaKind | null {
  switch (step.kind) {
    case 'dub':
      return step.dub?.language && step.dub.language !== 'Auto' ? null : 'dub';
    case 'audiobook':
      return null;
    case 'mix':
      return step.mix?.assetId ? null : 'mix';
    case 'export':
      return (step.export?.name?.length ?? 0) <= MAX_EXPORT_NAME ? null : 'export';
    default:
      return null;
  }
}

export function xeltoMediaSummary(step: MediaStep): string {
  switch (step.kind) {
    case 'dub':
      return step.dub?.language ?? '';
    case 'audiobook':
      return (step.book?.format ?? 'mp3').toUpperCase();
    case 'mix':
      return step.mix?.name ?? '';
    case 'export':
      return step.export?.name ?? '';
    default:
      return '';
  }
}

// ── background files (Mix)

export interface XeltoAsset {
  id: string;
  name: string;
  size: number;
  created_at: number;
}

const ASSETS = '/api/xelto/workflow-assets';

function useAssets() {
  const [assets, setAssets] = useState<XeltoAsset[]>([]);
  const refresh = useCallback(async () => {
    try {
      setAssets((await apiJson<{ assets: XeltoAsset[] }>(ASSETS)).assets);
    } catch {
      setAssets([]);
    }
  }, []);
  useEffect(() => {
    void refresh();
  }, [refresh]);
  return { assets, refresh };
}

function failure(error: unknown): string {
  return error instanceof ApiError ? error.detail : String(error);
}

// ── inspector fields

export function XeltoMediaStepFields({
  step,
  onChange,
}: {
  step: MediaStep;
  onChange(change: MediaSettings): void;
}) {
  if (step.kind === 'dub') return <DubFields step={step} onChange={onChange} />;
  if (step.kind === 'audiobook') return <BookFields step={step} onChange={onChange} />;
  if (step.kind === 'mix') return <MixFields step={step} onChange={onChange} />;
  if (step.kind === 'export') return <ExportFields step={step} onChange={onChange} />;
  return null;
}

const SELECT = { menuPortal: true, menuClassName: 'workflow-shared-select', buttonClassName: 'workflow-select-trigger' };

function ServerOnly() {
  const xt = useXt();
  return <p className="text-xs text-muted-foreground">{xt('workflow_http.server_only_note')}</p>;
}

function VoiceField({ value, onChange }: { value?: string; onChange(voiceId?: string): void }) {
  const { t } = useTranslation();
  const profiles = useProfiles();
  return (
    <>
      <label>{t('convert.target_voice')}</label>
      <VoiceSelector
        value={value || ''}
        onChange={(voiceId: string) => onChange(voiceId || undefined)}
        profiles={profiles.data || []}
        gallery={false}
        ariaLabel={t('convert.target_voice')}
        {...SELECT}
      />
    </>
  );
}

function DubFields({ step, onChange }: { step: MediaStep; onChange(change: MediaSettings): void }) {
  const { t } = useTranslation();
  const xt = useXt();
  const config = step.dub ?? { language: '' };
  const set = (change: Partial<XeltoDubConfig>) => onChange({ dub: { ...config, ...change } });
  return (
    <div className="grid gap-2">
      <ServerOnly />
      <label>{t('clone.language')}</label>
      <SearchableSelect
        value={config.language || ''}
        onChange={(language: string) => set({ language })}
        options={LANGUAGES.filter((language) => language !== 'Auto')}
        ariaLabel={t('clone.language')}
        {...SELECT}
      />
      <label>{t('dub.source_language')}</label>
      <SearchableSelect
        value={config.sourceLang || ''}
        onChange={(sourceLang: string) => set({ sourceLang: sourceLang || undefined })}
        options={[
          { value: '', label: t('clone.auto') },
          ...LANG_CODES.map((item) => ({ value: item.code, label: item.label })),
        ]}
        ariaLabel={t('dub.source_language')}
        {...SELECT}
      />
      <label>{t('settings.translate_quality')}</label>
      <SearchableSelect
        value={config.quality || 'fast'}
        onChange={(quality: XeltoDubQuality) => set({ quality: quality === 'fast' ? undefined : quality })}
        options={DUB_QUALITIES.map((value) => ({ value, label: t(`settings.translate_${value}`) }))}
        ariaLabel={t('settings.translate_quality')}
        {...SELECT}
      />
      <VoiceField value={config.voiceId} onChange={(voiceId) => set({ voiceId })} />
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={config.preserveBackground === true}
          onChange={(event) => set({ preserveBackground: event.target.checked })}
        />
        {xt('workflow_media.dub_keep_original')}
      </label>
      <p className="text-xs text-muted-foreground">{xt('workflow_media.dub_hint')}</p>
    </div>
  );
}

function BookFields({ step, onChange }: { step: MediaStep; onChange(change: MediaSettings): void }) {
  const { t } = useTranslation();
  const xt = useXt();
  const config: XeltoBookConfig = step.book ?? { format: 'mp3' };
  const set = (change: Partial<XeltoBookConfig>) => onChange({ book: { ...config, ...change } });
  return (
    <div className="grid gap-2">
      <ServerOnly />
      <VoiceField value={config.voiceId} onChange={(voiceId) => set({ voiceId })} />
      <label>{t('clone.language')}</label>
      <SearchableSelect
        value={config.language || 'Auto'}
        onChange={(language: string) => set({ language })}
        options={LANGUAGES.map((value) => ({ value, label: value === 'Auto' ? t('clone.auto') : value }))}
        ariaLabel={t('clone.language')}
        {...SELECT}
      />
      <label>{xt('workflow_media.book_format')}</label>
      <SearchableSelect
        value={config.format}
        onChange={(format: 'mp3' | 'm4b') => set({ format })}
        options={[
          { value: 'mp3', label: 'MP3' },
          { value: 'm4b', label: 'M4B' },
        ]}
        ariaLabel={xt('workflow_media.book_format')}
        {...SELECT}
      />
      <p className="text-xs text-muted-foreground">{xt('workflow_media.book_hint')}</p>
    </div>
  );
}

function MixFields({ step, onChange }: { step: MediaStep; onChange(change: MediaSettings): void }) {
  const xt = useXt();
  const { assets, refresh } = useAssets();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const config: XeltoMixConfig = step.mix ?? { assetId: '', name: '', gainDb: DEFAULT_GAIN_DB, loop: true };
  const set = (change: Partial<XeltoMixConfig>) => onChange({ mix: { ...config, ...change } });
  const upload = async (file: File) => {
    setBusy(true);
    try {
      const body = new FormData();
      body.append('file', file);
      const asset = await apiJson<XeltoAsset>(ASSETS, { method: 'POST', body });
      await refresh();
      set({ assetId: asset.id, name: asset.name });
    } catch (error) {
      toast.error(failure(error));
    } finally {
      setBusy(false);
    }
  };
  const remove = async (asset: XeltoAsset) => {
    try {
      await apiFetch(`${ASSETS}/${asset.id}`, { method: 'DELETE' });
      if (config.assetId === asset.id) set({ assetId: '', name: '' });
      await refresh();
    } catch (error) {
      toast.error(failure(error));
    }
  };
  return (
    <div className="grid gap-2">
      <ServerOnly />
      <fieldset className="grid gap-1 text-sm">
        <legend>{xt('workflow_media.mix_bed')}</legend>
        {!assets.length && <span className="text-xs text-muted-foreground">{xt('workflow_media.mix_no_beds')}</span>}
        {assets.map((asset) => (
          <div key={asset.id} className="flex items-center justify-between gap-2">
            <label className="flex min-w-0 items-center gap-2">
              <input
                type="radio"
                name={`mix-bed-${step.kind}`}
                checked={config.assetId === asset.id}
                onChange={() => set({ assetId: asset.id, name: asset.name })}
              />
              <span className="truncate">{asset.name}</span>
            </label>
            <Button
              type="button"
              size="icon-xs"
              variant="ghost"
              aria-label={xt('workflow_media.mix_remove', { name: asset.name })}
              onClick={() => void remove(asset)}
            >
              <XIcon aria-hidden="true" />
            </Button>
          </div>
        ))}
        {config.assetId && !assets.some((asset) => asset.id === config.assetId) && (
          <span role="status" className="text-xs text-destructive">
            {xt('workflow_run.mix_missing')}
          </span>
        )}
      </fieldset>
      <input
        ref={input}
        type="file"
        accept="audio/*,.wav,.mp3,.m4a,.ogg,.flac"
        className="hidden"
        aria-label={xt('workflow_media.mix_upload')}
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = '';
          if (file) void upload(file);
        }}
      />
      <div>
        <Button type="button" size="xs" variant="ghost" disabled={busy} onClick={() => input.current?.click()}>
          <UploadIcon aria-hidden="true" />
          {xt('workflow_media.mix_upload')}
        </Button>
      </div>
      <label className="grid gap-1 text-sm">
        {xt('workflow_media.mix_gain')}
        <Input
          type="number"
          min={MIN_GAIN_DB}
          max={MAX_GAIN_DB}
          step={1}
          value={config.gainDb}
          onChange={(event) => {
            const gain = Number(event.target.value);
            if (Number.isFinite(gain)) set({ gainDb: Math.min(MAX_GAIN_DB, Math.max(MIN_GAIN_DB, gain)) });
          }}
        />
      </label>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={config.loop} onChange={(event) => set({ loop: event.target.checked })} />
        {xt('workflow_media.mix_loop')}
      </label>
    </div>
  );
}

function ExportFields({ step, onChange }: { step: MediaStep; onChange(change: MediaSettings): void }) {
  const xt = useXt();
  const config = step.export ?? {};
  return (
    <div className="grid gap-2">
      <ServerOnly />
      <label className="grid gap-1 text-sm">
        {xt('workflow_media.export_name')}
        <Input
          maxLength={MAX_EXPORT_NAME}
          placeholder={xt('workflow_media.export_name_placeholder')}
          value={config.name ?? ''}
          onChange={(event) => onChange({ export: { name: event.target.value || undefined } })}
        />
      </label>
      <p className="text-xs text-muted-foreground">{xt('workflow_media.export_hint')}</p>
    </div>
  );
}

// ── Exports list (Projects): a workflow's copy is downloaded, not revealed

const EXPORT_PREFIX = 'workflow://';

/** The download a workflow export (`workflow://` destination) points to, else null. */
export function xeltoExportUrl(record: { id: string; destination_path: string }): string | null {
  return record.destination_path.startsWith(EXPORT_PREFIX)
    ? apiPath(`/api/xelto/exports/${encodeURIComponent(record.id)}`)
    : null;
}

/** Downloads a workflow export; returns false for any other record. */
export function xeltoDownloadExport(record: { id: string; destination_path: string; filename?: string }): boolean {
  const url = xeltoExportUrl(record);
  if (!url) return false;
  const link = document.createElement('a');
  link.href = url;
  link.download = record.filename || '';
  link.rel = 'noopener';
  document.body.append(link);
  link.click();
  link.remove();
  return true;
}

/** The Exports row button's content: "Download" for a workflow export, else upstream's. */
export function XeltoExportLabel({
  record,
  children,
}: {
  record: { id: string; destination_path: string };
  children: ReactNode;
}) {
  const xt = useXt();
  if (!xeltoExportUrl(record)) return <>{children}</>;
  return (
    <>
      <DownloadIcon aria-hidden="true" />
      {xt('workflow_media.export_download')}
    </>
  );
}
