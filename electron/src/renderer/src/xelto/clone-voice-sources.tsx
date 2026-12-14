// XELTO fork: where a voice for Clone comes from (fork plan E3).
//
// Clone lists only saved voices and offers an upload or a recording. Nothing
// said that a voice can also be designed from traits, that some engines ship
// ready-made voices (and which ones), or that a dub speaker's voice can be
// saved. This section names all three, with a link to each.
import { Link } from '@tanstack/react-router';
import { AudioLinesIcon, ClapperboardIcon, LibraryIcon, WandSparklesIcon } from 'lucide-react';
import { useContext, type ReactNode } from 'react';
import { QueryClientContext } from '@tanstack/react-query';
import { engineFamilyState, useEngines } from '@/hooks/use-engines';
import type { EnginesResponse } from '@/lib/api/types';
import { useXt } from './i18n';
import { useXeltoRestricted } from './session';

export interface PresetEngine {
  id: string;
  name: string;
  voices: number;
  active: boolean;
}

/** TTS engines that ship ready-made voices, the active one first. */
export function xeltoPresetEngines(data: EnginesResponse | undefined): PresetEngine[] {
  const tts = engineFamilyState(data, 'tts');
  if (!tts) return [];
  return tts.backends
    .filter((backend) => (backend.preset_voices?.length ?? 0) > 0)
    .map((backend) => ({
      id: backend.id,
      name: backend.display_name,
      voices: backend.preset_voices!.length,
      active: backend.id === tts.active,
    }))
    .sort((a, b) => Number(b.active) - Number(a.active) || a.name.localeCompare(b.name));
}

function Source({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return (
    <li className="flex items-start gap-2.5 text-sm">
      <span aria-hidden="true" className="mt-0.5 shrink-0 text-muted-foreground [&_svg]:size-4">
        {icon}
      </span>
      <span className="min-w-0 text-muted-foreground">{children}</span>
    </li>
  );
}

const LINK = 'font-medium text-foreground underline-offset-2 hover:underline';

/** Upstream tests mount the voice picker without a query client; then it stays out. */
export function XeltoCloneVoiceSources() {
  const client = useContext(QueryClientContext);
  return client ? <VoiceSources /> : null;
}

function VoiceSources() {
  const xt = useXt();
  const restricted = useXeltoRestricted();
  const engines = xeltoPresetEngines(useEngines().data);
  const active = engines.find((engine) => engine.active);
  const list = engines
    .map((engine) => xt('clone.preset_engine', { engine: engine.name, count: engine.voices }))
    .join(', ');
  return (
    <section data-slot="xelto-voice-sources" className="space-y-2">
      <h3 className="text-sm font-semibold">{xt('clone.sources_title')}</h3>
      <ul className="space-y-2">
        <Source icon={<WandSparklesIcon />}>
          <Link to="/design" className={LINK}>
            {xt('clone.source_design')}
          </Link>{' '}
          {xt('clone.source_design_hint')}
        </Source>
        {engines.length > 0 && (
          <Source icon={<LibraryIcon />}>
            <span className="font-medium text-foreground">{xt('clone.source_presets')}</span>{' '}
            {list}.{' '}
            {active
              ? xt('clone.source_presets_active', { engine: active.name })
              : xt('clone.source_presets_switch')}
            {!active && !restricted && (
              <>
                {' '}
                <Link to="/settings/models/$family" params={{ family: 'tts' }} className={LINK}>
                  {xt('clone.source_models')}
                </Link>
              </>
            )}
          </Source>
        )}
        <Source icon={<ClapperboardIcon />}>
          <Link to="/dub" className={LINK}>
            {xt('clone.source_dub')}
          </Link>{' '}
          {xt('clone.source_dub_hint')}
        </Source>
        <Source icon={<AudioLinesIcon />}>{xt('clone.source_upload_hint')}</Source>
      </ul>
    </section>
  );
}
