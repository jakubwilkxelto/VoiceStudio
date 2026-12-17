// XELTO fork (G6.2): a step's state and value on its node, and in full in the
// panel beside the canvas. Renders nothing where workflows run in the browser.
import { useEffect, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import {
  CheckCircle2Icon,
  CircleAlertIcon,
  ClockIcon,
  CopyIcon,
  DownloadIcon,
  LoaderCircleIcon,
  PlayIcon,
  SkipForwardIcon,
  SquareIcon,
  TriangleAlertIcon,
} from 'lucide-react';
import { toast } from 'sonner';
import { PlayInDockButton } from '@/components/now-playing-dock';
import { Button } from '@/components/ui/button';
import { stepSetupIssue, type WorkflowStep } from '@/features/workflows/workflow-model';
import { apiFetch, apiPath, describeError } from '@/lib/api/client';
import { useXt } from './i18n';
import { XeltoAiSummary } from './workflow-ai-steps';
import {
  canRunAlone,
  INPUT_KINDS,
  isStale,
  type RunResult,
  type ShownEntry,
} from './workflow-canvas-model';
import { useXeltoCanvas, type CanvasRun } from './workflow-canvas-run';
import { duration } from './workflow-history';
import { RunError } from './workflow-server-run';

const ICON = {
  waiting: ClockIcon,
  running: LoaderCircleIcon,
  done: CheckCircle2Icon,
  failed: CircleAlertIcon,
  cancelled: SquareIcon,
} as const;

function useStepName() {
  const { t } = useTranslation();
  return (step: { title?: string; kind?: string }) =>
    step.title || (step.kind ? t(`workflows.step_${step.kind}`) : '');
}

/** Why a step cannot be run on its own now: the key of a sentence, or null. */
function blockedReason(canvas: CanvasRun, step: WorkflowStep): string | null {
  const need = canvas.unready(step);
  if (need) return `workflowRun.invalid_unready_${need}`;
  const issue = stepSetupIssue(step);
  return issue ? `workflowRun.invalid_${issue}` : null;
}

function StateLine({ entry, stale }: { entry: ShownEntry; stale: boolean }) {
  const xt = useXt();
  const Icon = stale ? TriangleAlertIcon : ICON[entry.state];
  let label = xt(`workflow_server.status_${entry.state === 'waiting' ? 'queued' : entry.state}`);
  if (stale) label = xt('workflow_canvas.stale');
  else if (entry.branch) label = xt(`workflow_canvas.branch_${entry.branch}`);
  else if (entry.reused) label = xt('workflow_canvas.reused');
  else if (entry.state === 'done' && entry.ms !== undefined) label += ` · ${duration(entry.ms)}`;
  return (
    <span
      className="xelto-node-result__line"
      data-state={entry.state}
      data-stale={stale}
      title={stale ? xt('workflow_canvas.stale_hint') : undefined}
    >
      <Icon
        size={13}
        className={entry.state === 'running' ? 'animate-spin' : undefined}
        aria-hidden="true"
      />
      <span>{label}</span>
    </span>
  );
}

/** Something to press inside a node: React Flow would otherwise drag or select it. */
function Pressable({ className, children }: { className: string; children: ReactNode }) {
  return (
    <div className={`nodrag nopan ${className}`} onClick={(event) => event.stopPropagation()}>
      {children}
    </div>
  );
}

/** On the node: buttons, state, and the value in brief. */
export function XeltoNodeResult({ step }: { step: WorkflowStep }) {
  const canvas = useXeltoCanvas();
  return canvas ? <NodeResult canvas={canvas} step={step} /> : null;
}

function NodeResult({ canvas, step }: { canvas: CanvasRun; step: WorkflowStep }) {
  const { t } = useTranslation();
  const xt = useXt();
  const name = useStepName();
  if (step.kind === 'end')
    return canvas.results.length ? (
      <span className="workflow-node__summary">
        {xt('workflow_canvas.results', { count: canvas.results.length })}
      </span>
    ) : null;
  if (INPUT_KINDS.includes(step.kind)) {
    const own =
      step.kind === 'start'
        ? Boolean(step.scripts?.length || step.text.trim())
        : Boolean(step.media?.length);
    return own ? null : (
      <span className="workflow-node__summary">{xt('workflow_canvas.input_on_run')}</span>
    );
  }
  const entry = canvas.steps[step.id];
  const stale = entry ? isStale(canvas.document, step.id, entry) : false;
  const need = canvas.unready(step);
  const reason = blockedReason(canvas, step);
  const off = canvas.live || canvas.busy || reason !== null;
  return (
    <>
      <XeltoAiSummary step={step} />
      {need && (
        <span className="workflow-node__badge" title={xt(`workflow_run.invalid_unready_${need}`)}>
          <CircleAlertIcon size={12} aria-hidden="true" />
          {xt('workflow_canvas.unready')}
        </span>
      )}
      {entry && (
        <div className="xelto-node-result" data-stale={stale}>
          <StateLine entry={entry} stale={stale} />
          {entry.state === 'failed' && entry.error && (
            <span className="xelto-node-result__text" data-state="failed">
              <RunError error={entry.error} />
            </span>
          )}
          {entry.value?.kind === 'text' && (
            <span className="xelto-node-result__text">{entry.value.text}</span>
          )}
          {entry.value?.kind === 'audio' && entry.kept && (
            <Pressable className="w-fit">
              <PlayInDockButton
                showLabel
                src={apiPath(entry.value.url)}
                source={`workflow-${entry.value.url}`}
                title={name(step)}
                kind="audio"
              />
            </Pressable>
          )}
        </div>
      )}
      {canRunAlone(step.kind) && (
        <Pressable className="xelto-node-actions">
          {(['step', 'from'] as const).map((mode) => {
            const label = xt(`workflow_canvas.run_${mode}`);
            return (
              <Button
                key={mode}
                size="icon-xs"
                variant="ghost"
                disabled={off}
                aria-label={`${label}: ${name(step)}`}
                title={reason ? t(reason) : label}
                onClick={() => void canvas.start(mode, step.id)}
              >
                {mode === 'step' ? <PlayIcon /> : <SkipForwardIcon />}
              </Button>
            );
          })}
        </Pressable>
      )}
    </>
  );
}

/** A text value in full; the run's detail carries only its beginning. */
function TextValue({ text, chars, url }: { text: string; chars?: number; url?: string }) {
  const xt = useXt();
  const [full, setFull] = useState<string | null>(null);
  useEffect(() => setFull(null), [url, text]);
  const cut = full === null && chars !== undefined && chars > text.length;
  const whole = async () => (cut && url ? (await apiFetch(url)).text() : (full ?? text));
  const withWhole = (action: (value: string) => unknown) => () =>
    void whole()
      .then(action)
      .catch((error) => toast.error(describeError(error)));
  return (
    <div className="grid gap-1.5">
      <p className="studio-scrollbar max-h-64 overflow-y-auto rounded-md border p-2 text-sm whitespace-pre-wrap [overflow-wrap:anywhere]">
        {full ?? text}
        {cut && '…'}
      </p>
      <div className="flex gap-1">
        {cut && (
          <Button size="xs" variant="ghost" onClick={withWhole(setFull)}>
            {xt('workflow_canvas.show_all')}
          </Button>
        )}
        <Button
          size="xs"
          variant="ghost"
          onClick={withWhole((value) => navigator.clipboard.writeText(value))}
        >
          <CopyIcon aria-hidden="true" />
          {xt('workflow_server.copy')}
        </Button>
      </div>
    </div>
  );
}

function AudioValue({ url }: { url: string }) {
  const xt = useXt();
  const label = xt('workflow_media.export_download');
  return (
    <div className="flex items-center gap-2">
      <audio controls preload="none" src={apiPath(url)} className="h-9 min-w-0 flex-1" />
      <a
        className="grid size-7 place-items-center rounded-md hover:bg-accent"
        href={apiPath(url)}
        download
        aria-label={label}
        title={label}
      >
        <DownloadIcon size={15} aria-hidden="true" />
      </a>
    </div>
  );
}

/** Every result of a clip, with the step that made it when there are several. */
export function XeltoResults({ results }: { results: RunResult[] }) {
  const name = useStepName();
  return (
    <div className="grid gap-2">
      {results.map((result, index) => (
        <div key={index} className="grid gap-1">
          {results.length > 1 && (
            <span className="text-xs text-muted-foreground">
              {index + 1}. {name({ title: result.title, kind: result.step_kind })}
            </span>
          )}
          {result.kind === 'audio' && result.url && <AudioValue url={result.url} />}
          {result.kind === 'text' && <TextValue text={result.text ?? ''} />}
        </div>
      ))}
    </div>
  );
}

/** In the step's panel: run buttons and the whole value. */
export function XeltoStepResult({ step }: { step: WorkflowStep }) {
  const canvas = useXeltoCanvas();
  return canvas ? <StepResult canvas={canvas} step={step} /> : null;
}

function StepResult({ canvas, step }: { canvas: CanvasRun; step: WorkflowStep }) {
  const { t } = useTranslation();
  const xt = useXt();
  const items = canvas.run?.items ?? [];
  const clip = items.length > 1 ? items[canvas.clip]?.name : undefined;
  if (step.kind === 'end') {
    if (!canvas.results.length) return null;
    return (
      <section className="grid gap-2" aria-label={xt('workflow_canvas.result')}>
        <h3 className="text-sm font-medium">
          {xt('workflow_canvas.result')}
          {clip && ` · ${clip}`}
        </h3>
        <XeltoResults results={canvas.results} />
      </section>
    );
  }
  if (!canRunAlone(step.kind)) return null;
  const entry = canvas.steps[step.id];
  const stale = entry ? isStale(canvas.document, step.id, entry) : false;
  const reason = blockedReason(canvas, step);
  const off = canvas.live || canvas.busy || reason !== null;
  return (
    <section className="grid gap-2" aria-label={xt('workflow_canvas.result')}>
      {canvas.unready(step) && reason && (
        <p className="workflow-inspector__issue" role="status">
          <CircleAlertIcon size={14} aria-hidden="true" />
          {t(reason)}
        </p>
      )}
      <div className="flex flex-wrap gap-1.5">
        {(['step', 'from'] as const).map((mode) => (
          <Button
            key={mode}
            size="xs"
            variant="outline"
            disabled={off}
            onClick={() => void canvas.start(mode, step.id)}
          >
            {mode === 'step' ? <PlayIcon aria-hidden="true" /> : <SkipForwardIcon aria-hidden="true" />}
            {xt(`workflow_canvas.run_${mode}`)}
          </Button>
        ))}
      </div>
      {entry && (
        <div className="xelto-node-result" data-stale={stale}>
          <span className="flex min-w-0 items-center gap-1.5">
            <StateLine entry={entry} stale={stale} />
            {clip && <span className="truncate text-muted-foreground">· {clip}</span>}
          </span>
          {entry.state === 'failed' && entry.error && (
            <span className="text-destructive">
              <RunError error={entry.error} />
            </span>
          )}
          {entry.value && !entry.kept && (
            <span className="text-muted-foreground">{xt('workflow_canvas.value_gone')}</span>
          )}
          {entry.value?.kind === 'text' && (
            <TextValue
              text={entry.value.text}
              chars={entry.kept ? entry.value.chars : undefined}
              url={entry.value.url}
            />
          )}
          {entry.value?.kind === 'audio' && entry.kept && <AudioValue url={entry.value.url} />}
        </div>
      )}
    </section>
  );
}
