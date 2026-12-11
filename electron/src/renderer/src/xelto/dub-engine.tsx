// XELTO fork: which voice engine the dub will use and whether it can clone (fork plan D2).
//
// Dubbing synthesizes with the globally active TTS engine. Upstream never named
// it in the dub flow, so an engine that cannot clone (Wilga, KittenTTS…) only
// surfaced as a raw 400 from /dub/plan. The cloning flag comes from /engines
// (`supports_cloning`; null = depends on the selected model).
import { useContext } from 'react';
import { QueryClientContext } from '@tanstack/react-query';
import { Link, useRouter } from '@tanstack/react-router';
import { AudioLinesIcon, TriangleAlertIcon } from 'lucide-react';
import { buttonVariants } from '@/components/ui/button';
import { useEngines } from '@/hooks/use-engines';
import type { EngineBackend } from '@/lib/api/types';
import { cn } from '@/lib/utils';
import { useXt } from './i18n';
import { useXeltoRestricted } from './session';

type Xt = ReturnType<typeof useXt>;

export type DubEngineLine = { tone: 'ok' | 'warning'; text: string };

export function xeltoDubEngineLine(engine: EngineBackend | null, xt: Xt): DubEngineLine | null {
  if (!engine) return null;
  const name = engine.display_name || engine.id;
  if (engine.supports_cloning === false)
    return { tone: 'warning', text: xt('dub.engine_no_clone', { engine: name }) };
  if (engine.supports_cloning == null)
    return { tone: 'ok', text: xt('dub.engine_clone_depends', { engine: name }) };
  return { tone: 'ok', text: xt('dub.engine_clones', { engine: name }) };
}

/** Renders nothing outside the app's query client (upstream tests mount the review bare). */
export function XeltoDubEngine() {
  const client = useContext(QueryClientContext);
  return client ? <DubEngineLineView /> : null;
}

function DubEngineLineView() {
  const linkable = Boolean(useRouter({ warn: false }));
  const xt = useXt();
  const { activeTts } = useEngines();
  const restricted = useXeltoRestricted();
  const line = xeltoDubEngineLine(activeTts, xt);
  if (!line) return null;
  const warning = line.tone === 'warning';
  const Icon = warning ? TriangleAlertIcon : AudioLinesIcon;
  return (
    <div
      role={warning ? 'alert' : undefined}
      data-testid="xelto-dub-engine"
      className={cn(
        'flex flex-wrap items-center gap-x-2 gap-y-1 text-xs',
        warning ? 'text-warning' : 'text-muted-foreground',
      )}
    >
      <Icon aria-hidden="true" className="size-3.5 shrink-0" />
      <span className="min-w-0 flex-1">{line.text}</span>
      {restricted || !linkable ? (
        warning && restricted && <span>{xt('dub.engine_ask_admin')}</span>
      ) : (
        <Link
          to="/settings/models/$family"
          params={{ family: 'tts' }}
          className={buttonVariants({ variant: warning ? 'outline' : 'ghost', size: 'xs' })}
        >
          {xt('dub.engine_models')}
        </Link>
      )}
    </div>
  );
}
