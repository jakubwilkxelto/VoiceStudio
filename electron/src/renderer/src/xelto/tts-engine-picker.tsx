// XELTO fork V1: composer picker for the engine a take renders on. The list is
// every installed, runnable TTS engine; "Settings" follows Settings → Models.
import { useQuery } from '@tanstack/react-query';
import { getEngines } from '@/lib/api/engines';
import type { EngineBackend } from '@/lib/api/types';
import { queryKeys } from '@/lib/query';
// @ts-expect-error Shared JSX component has no declaration file.
import SearchableSelect from '@shared/components/SearchableSelect';
import { useXt } from './i18n';
import { chosenBackend, setXeltoEngineChoice, useXeltoEngineChoice } from './tts-engine-choice';

const FOLLOW_SETTINGS = '';

type Xt = ReturnType<typeof useXt>;

interface EngineOption {
  value: string;
  name: string;
  details: string;
  /** Searchable text: name and capabilities. */
  label?: string;
}

/** Short capability summary, e.g. "clones · 10 languages". */
export function engineCapabilities(backend: EngineBackend, xt: Xt): string {
  const parts: string[] = [];
  if (backend.supports_cloning !== false) parts.push(xt('tts_engine.cap_clone'));
  if (backend.preset_voices?.length) {
    parts.push(xt('tts_engine.cap_presets', { count: backend.preset_voices.length }));
  }
  if (backend.supports_voice_design) parts.push(xt('tts_engine.cap_design'));
  const languages = backend.supported_language_names?.length;
  parts.push(
    languages ? xt('tts_engine.cap_languages', { count: languages }) : xt('tts_engine.cap_multi'),
  );
  return parts.join(' · ');
}

export function XeltoTtsEnginePicker({ disabled = false }: { disabled?: boolean }) {
  const xt = useXt();
  const choice = useXeltoEngineChoice();
  // The raw cached response (`useEngines` owns fetching and polling): `tts.active`
  // here is the Settings engine, not the choice.
  const { data } = useQuery({ queryKey: queryKeys.engines, queryFn: getEngines, enabled: false });
  const backends = (data?.tts?.backends ?? []).filter((backend) => backend.available);
  const settingsEngine = data?.tts?.backends?.find((backend) => backend.id === data.tts.active);
  if (backends.length < 2) return null;
  const value = chosenBackend(data, choice)?.id ?? FOLLOW_SETTINGS;
  const options: EngineOption[] = [
    {
      value: FOLLOW_SETTINGS,
      name: xt('tts_engine.follow_settings', { engine: settingsEngine?.display_name ?? '—' }),
      details: settingsEngine ? engineCapabilities(settingsEngine, xt) : '',
    },
    ...backends.map((backend) => ({
      value: backend.id,
      name: backend.display_name,
      details: engineCapabilities(backend, xt),
    })),
  ].map((option) => ({ ...option, label: `${option.name} — ${option.details}` }));
  const current = backends.find((backend) => backend.id === value) ?? settingsEngine;
  const details = options.find((option) => option.value === value)?.details;
  return (
    // Its own composer row (above language, quality and Synthesize). In a
    // narrow composer the trigger fills the row; from @md it fits the name,
    // and from @lg the capabilities of the current engine follow it.
    <div className="mb-1.5 flex min-w-0 items-center gap-2 px-2 text-xs">
      <label className="flex min-w-0 flex-1 items-center gap-1.5 @md/composer:flex-none" title={xt('tts_engine.hint')}>
        <span className="shrink-0 text-muted-foreground">{xt('tts_engine.label')}</span>
        <span className="inline-flex min-w-0 flex-1 @md/composer:flex-none">
          <SearchableSelect
            options={options}
            value={value}
            onChange={(id: string) => setXeltoEngineChoice(id || null)}
            renderValue={() => current?.display_name ?? xt('tts_engine.label')}
            renderOption={(option: EngineOption) => (
              // Two wrapping lines instead of one truncated row.
              <span className="block py-0.5 whitespace-normal">
                <span className="block">{option.name}</span>
                {option.details && (
                  <span className="block text-[0.65rem] text-muted-foreground">{option.details}</span>
                )}
              </span>
            )}
            ariaLabel={xt('tts_engine.label')}
            size="sm"
            buttonClassName="rounded-md border border-border/60 bg-background px-1.5 py-1 text-xs"
            menuPortal
            disabled={disabled}
          />
        </span>
      </label>
      {details && (
        <span className="hidden min-w-0 truncate text-muted-foreground @lg/composer:block" aria-hidden="true">
          {details}
        </span>
      )}
    </div>
  );
}
