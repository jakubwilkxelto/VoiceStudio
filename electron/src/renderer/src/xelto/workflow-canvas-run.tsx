// XELTO fork (G6.2): running a workflow from the canvas, on the server.
//
// In multi-user mode this is what "Run" does: every kind of step runs, the page
// may be closed meanwhile, and each step shows its state and value. Elsewhere the
// provider gives nothing and upstream's own Run (in the browser) stays.
import './workflow-canvas.css';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { useTranslation } from 'react-i18next';
import { Panel } from '@xyflow/react';
import { ChevronDownIcon, LoaderCircleIcon, PlayIcon, SquareIcon, TriangleAlertIcon } from 'lucide-react';
import { toast } from 'sonner';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/popover';
import { Button, buttonVariants } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Textarea } from '@/components/ui/textarea';
import type { WorkflowDocument, WorkflowStep } from '@/features/workflows/workflow-model';
import { loadWorkflowMedia } from '@/features/workflows/workflow-run-store';
import { ApiError, apiJson } from '@/lib/api/client';
import { cn } from '@/lib/utils';
import { useXt } from './i18n';
import {
  inputStep,
  isLive,
  ownInput,
  shownCount,
  shownResults,
  shownSteps,
  type RunDetail,
  type RunMode,
  type RunResult,
  type ShownEntry,
} from './workflow-canvas-model';
import { RunError } from './workflow-server-run';
import { useXeltoWorkflowServer } from './workflow-sync';

export const CANVAS_POLL_MS = 1000;

type Need = 'llm' | 'translate_llm' | 'isolate' | 'sfx';
type Readiness = Partial<Record<Need, { ready: boolean; reason: string | null }>>;
export interface GivenInput {
  text?: string;
  audio?: File[];
  documents?: File[];
}
interface Ask {
  mode: RunMode;
  step?: string;
}

export interface CanvasRun {
  document: WorkflowDocument;
  run: RunDetail | undefined;
  live: boolean;
  busy: boolean;
  clip: number;
  setClip(clip: number): void;
  steps: Record<string, ShownEntry>;
  results: RunResult[];
  start(mode: RunMode, step?: string, given?: GivenInput): Promise<void>;
  stop(): Promise<void>;
  askInput(ask: Ask): void;
  /** What a step needs that this server does not have, or null. */
  unready(step: WorkflowStep): Need | null;
}

const CanvasRunContext = createContext<CanvasRun | null>(null);

/** Null outside multi-user mode, where the browser runs workflows itself. */
export function useXeltoCanvas(): CanvasRun | null {
  return useContext(CanvasRunContext);
}

export function stepNeed(step: Pick<WorkflowStep, 'kind' | 'provider'>): Need | null {
  if (step.kind === 'translate') return step.provider === 'openai' ? 'translate_llm' : null;
  return step.kind === 'llm' || step.kind === 'isolate' || step.kind === 'sfx' ? step.kind : null;
}

/** Wraps the workflow page; `document` is the open workflow. */
export function XeltoCanvasRunProvider({
  document,
  children,
}: {
  document: WorkflowDocument;
  children: ReactNode;
}) {
  const server = useXeltoWorkflowServer();
  const run = useServerCanvas(document, server?.flush ?? null);
  return (
    <CanvasRunContext.Provider value={server ? run.canvas : null}>
      {children}
      {server && run.dialog}
    </CanvasRunContext.Provider>
  );
}

const runPath = (id: string) => `/api/xelto/runs/${encodeURIComponent(id)}`;
const loadRun = (id: string) => apiJson<RunDetail>(runPath(id));

/** The newest runs, back to the last whole one: what the canvas shows when it opens. */
async function loadRuns(workflow: string): Promise<RunDetail[]> {
  const query = new URLSearchParams({ workflow, limit: '6' });
  const { runs } = await apiJson<{ runs: { id: string; mode: RunMode | null; status: string }[] }>(
    `/api/xelto/runs?${query}`,
  );
  return Promise.all(runs.slice(0, shownCount(runs)).map((run) => loadRun(run.id)));
}

function errorCode(error: unknown): string | null {
  const code =
    error instanceof ApiError ? (error.payload as { code?: unknown } | null)?.code : undefined;
  return typeof code === 'string' ? code : null;
}

/** The recordings added to the workflow in this browser, or null when one is not here. */
async function ownRecordings(document: WorkflowDocument, ids: string[]): Promise<File[] | null> {
  const added = new Map((inputStep(document)?.media ?? []).map((file) => [file.id, file]));
  try {
    return await Promise.all(
      ids.map(async (id) => {
        const blob = await loadWorkflowMedia(id);
        return new File([blob], added.get(id)?.name ?? 'audio', { type: blob.type });
      }),
    );
  } catch {
    return null; // Added in another browser.
  }
}

function useServerCanvas(document: WorkflowDocument, flush: (() => Promise<boolean>) | null) {
  const { t, i18n } = useTranslation();
  const xt = useXt();
  const id = document.id;
  // Tagged with the workflow they belong to: switching shows nothing of the last one.
  const [loaded, setLoaded] = useState<{ id: string; runs: RunDetail[] }>({ id, runs: [] });
  const runs = useMemo(() => (loaded.id === id ? loaded.runs : []), [loaded, id]);
  const [busy, setBusy] = useState(false);
  const [chosen, setChosen] = useState<number | null>(null);
  const [asking, setAsking] = useState<Ask | null>(null);
  const [readiness, setReadiness] = useState<Readiness>({});
  const starting = useRef(false);
  const latest = useRef({ document, runs });
  latest.current = { document, runs };
  const on = flush !== null;

  const keep = useCallback(
    (update: (runs: RunDetail[]) => RunDetail[]) =>
      setLoaded((current) => {
        const next = update(current.id === id ? current.runs : []);
        return { id, runs: next.slice(0, shownCount(next)) };
      }),
    [id],
  );

  useEffect(() => {
    if (!on) return;
    let open = true;
    setChosen(null);
    setAsking(null);
    // No runs yet, or a server that does not answer, is an empty canvas.
    loadRuns(id).then(
      (found) => open && keep((current) => (current.length ? current : found)),
      () => {},
    );
    return () => {
      open = false;
    };
  }, [id, on, keep]);

  const needs = useMemo(
    () => [...new Set(document.steps.map(stepNeed).filter((need) => need !== null))].sort().join(),
    [document.steps],
  );
  useEffect(() => {
    if (!on || !needs) return;
    let open = true;
    apiJson<Readiness>('/api/xelto/step-readiness').then(
      (found) => open && setReadiness(found),
      () => {}, // The server checks again when the run starts.
    );
    return () => {
      open = false;
    };
  }, [on, needs]);

  const run = runs[0];
  const live = isLive(run);
  const runId = run?.id;
  useEffect(() => {
    if (!live || !runId) return;
    let open = true;
    const timer = window.setInterval(() => {
      loadRun(runId).then(
        (next) =>
          open &&
          keep((current) => (current[0]?.id === next.id ? [next, ...current.slice(1)] : current)),
        () => {}, // The next poll tries again.
      );
    }, CANVAS_POLL_MS);
    return () => {
      open = false;
      window.clearInterval(timer);
    };
  }, [live, runId, keep]);

  const say = useCallback(
    (error: unknown) => {
      const code = errorCode(error);
      const key = code ? `workflowRun.invalid_${code}` : '';
      const message = error instanceof Error ? error.message : String(error);
      if (key && i18n.exists(key)) toast.error(t(key));
      else if (error instanceof ApiError && error.status === 413)
        toast.error(xt('workflow_canvas.too_large'));
      else
        toast.error(i18n.exists(message) ? t(message) : message || xt('workflow_server.failed'));
    },
    [i18n, t, xt],
  );

  const start = useCallback(
    async (mode: RunMode, step?: string, given?: GivenInput) => {
      if (starting.current || !flush) return;
      starting.current = true;
      setBusy(true);
      const scope: Record<string, string> = { mode, ...(step && { step }) };
      const post = (body: BodyInit) =>
        apiJson<{ run_id: string }>(`/api/xelto/workflows/${encodeURIComponent(id)}/run`, {
          method: 'POST',
          body,
        });
      const upload = (field: string, files: File[]) => {
        const form = new FormData();
        for (const [key, value] of Object.entries(scope)) form.append(key, value);
        for (const file of files) form.append(field, file, file.name);
        return form;
      };
      /** The request's body, or null when the user has to give the input first. */
      const request = async (noBase: boolean): Promise<BodyInit | null> => {
        if (given?.audio?.length) return upload('audio', given.audio);
        if (given?.documents?.length) return upload('document', given.documents);
        if (given?.text) return JSON.stringify({ ...scope, text: given.text });
        const current = latest.current;
        const own = ownInput(current.document, current.runs, mode === 'step' || mode === 'from', noBase);
        if (!own) return null;
        if ('base' in own) return JSON.stringify({ ...scope, base_run: own.base });
        if ('text' in own) return JSON.stringify(scope);
        const files = await ownRecordings(current.document, own.media);
        return files && upload('audio', files);
      };
      try {
        if (!(await flush())) throw new Error(xt('workflow_server.not_saved'));
        let body = await request(false);
        let started: { run_id: string } | null = null;
        try {
          started = body ? await post(body) : null;
        } catch (error) {
          // The earlier run's input was cleared meanwhile: send it again.
          if (errorCode(error) !== 'base_run') throw error;
          body = await request(true);
          started = body ? await post(body) : null;
        }
        if (!started) {
          setAsking({ mode, step });
          return;
        }
        const next = await loadRun(started.run_id);
        setAsking(null);
        setChosen(null);
        keep((current) => [next, ...current]);
      } catch (error) {
        say(error);
      } finally {
        starting.current = false;
        setBusy(false);
      }
    },
    [flush, id, keep, say, xt],
  );

  const stop = useCallback(async () => {
    if (!runId) return;
    try {
      await apiJson(`${runPath(runId)}/cancel`, { method: 'POST' });
      const next = await loadRun(runId);
      keep((current) => (current[0]?.id === next.id ? [next, ...current.slice(1)] : current));
    } catch (error) {
      say(error);
    }
  }, [runId, keep, say]);

  // Follows the clip being worked on until the user picks one.
  const working = live ? (run?.items.findIndex((item) => item.state === 'running') ?? -1) : -1;
  const last = Math.max(0, (run?.items.length ?? 1) - 1);
  const clip = Math.min(chosen ?? Math.max(0, working), last);
  const canvas = useMemo<CanvasRun>(
    () => ({
      document,
      run,
      live,
      busy,
      clip,
      steps: shownSteps(runs, clip),
      results: shownResults(runs, clip),
      start,
      stop,
      setClip: setChosen,
      askInput: setAsking,
      unready: (step) => {
        const need = stepNeed(step);
        return need && readiness[need]?.ready === false ? need : null;
      },
    }),
    [document, run, live, busy, clip, runs, start, stop, readiness],
  );
  const dialog = asking && (
    <RunInputDialog
      audio={inputStep(document)?.kind === 'audio'}
      busy={busy}
      onClose={() => setAsking(null)}
      onRun={(given) => void start(asking.mode, asking.step, given)}
    />
  );
  return { canvas, dialog };
}

/** "Run", its menu and "Stop", in place of upstream's Run button. */
export function XeltoRunControls({ canvas, blocked }: { canvas: CanvasRun; blocked: boolean }) {
  const { t } = useTranslation();
  const xt = useXt();
  const [menu, setMenu] = useState(false);
  if (canvas.live)
    return (
      <Button size="sm" variant="destructive" onClick={() => void canvas.stop()}>
        <SquareIcon size={14} aria-hidden="true" />
        {t('common.stop')}
      </Button>
    );
  const missing = canvas.document.steps.find((step) => canvas.unready(step));
  const off = blocked || canvas.busy || Boolean(missing);
  const pick = (action: () => void) => () => {
    setMenu(false);
    action();
  };
  return (
    <>
      {missing && !blocked && (
        <span
          className="workflow-run-blocked"
          title={xt(`workflow_run.invalid_unready_${canvas.unready(missing)}`)}
        >
          <TriangleAlertIcon size={13} aria-hidden="true" />
          {t('workflows.run_blocked', {
            step: missing.title || t(`workflows.step_${missing.kind}`),
          })}
        </span>
      )}
      <div className="flex">
        <Button
          size="sm"
          className="rounded-e-none"
          disabled={off}
          aria-describedby={blocked ? 'workflow-run-blocked' : undefined}
          aria-busy={canvas.busy}
          onClick={() => void canvas.start('changed')}
        >
          {canvas.busy ? (
            <LoaderCircleIcon size={15} className="animate-spin" aria-hidden="true" />
          ) : (
            <PlayIcon size={15} aria-hidden="true" />
          )}
          {t('workflowRun.run')}
        </Button>
        <Popover open={menu} onOpenChange={setMenu}>
          <PopoverTrigger
            disabled={off}
            aria-label={xt('workflow_canvas.run_options')}
            className={cn(buttonVariants({ size: 'sm' }), 'ms-px rounded-s-none px-1.5')}
          >
            <ChevronDownIcon size={14} aria-hidden="true" />
          </PopoverTrigger>
          <PopoverContent align="end" className="grid w-64 gap-0.5 p-1">
            <MenuItem
              label={xt('workflow_canvas.run_all')}
              hint={xt('workflow_canvas.run_all_hint')}
              onClick={pick(() => void canvas.start('all'))}
            />
            <MenuItem
              label={xt('workflow_canvas.run_other')}
              hint={xt('workflow_canvas.run_other_hint')}
              onClick={pick(() => canvas.askInput({ mode: 'changed' }))}
            />
          </PopoverContent>
        </Popover>
      </div>
    </>
  );
}

function MenuItem({ label, hint, onClick }: { label: string; hint: string; onClick(): void }) {
  return (
    <button
      type="button"
      className="grid gap-0.5 rounded-md px-2.5 py-1.5 text-left text-sm outline-none hover:bg-accent focus-visible:bg-accent"
      onClick={onClick}
    >
      {label}
      <span className="text-xs text-muted-foreground">{hint}</span>
    </button>
  );
}

/** Over the canvas: how the run goes and which clip the steps show. */
export function XeltoCanvasStatus() {
  const canvas = useXeltoCanvas();
  const xt = useXt();
  const run = canvas?.run;
  if (!canvas || !run) return null;
  const finished = run.items.filter((item) => item.state === 'done').length;
  return (
    <Panel position="bottom-center">
      <div className="xelto-canvas-status" role="status">
        {canvas.live && <LoaderCircleIcon size={14} className="animate-spin" aria-hidden="true" />}
        <span>
          {xt(`workflow_server.status_${run.status}`)}
          {run.items.length > 1 && ` · ${finished}/${run.items.length}`}
          {!canvas.live && ` · ${new Date(run.created_at * 1000).toLocaleString()}`}
        </span>
        {run.items.length > 1 && (
          <select
            className="h-6 max-w-52 rounded-md border bg-transparent px-1.5"
            aria-label={xt('workflow_canvas.clip')}
            value={canvas.clip}
            onChange={(event) => canvas.setClip(Number(event.target.value))}
          >
            {run.items.map((item, index) => (
              <option key={index} value={index}>
                {`${index + 1}. ${item.name} · ${xt(`workflow_server.status_${item.state === 'ready' ? 'queued' : item.state}`)}`}
              </option>
            ))}
          </select>
        )}
        {run.error && (
          <span className="text-destructive">
            <RunError error={run.error} />
          </span>
        )}
      </div>
    </Panel>
  );
}

/** Asks for the run's input when the workflow has none of its own, or another is wanted. */
function RunInputDialog({
  audio,
  busy,
  onClose,
  onRun,
}: {
  audio: boolean;
  busy: boolean;
  onClose(): void;
  onRun(given: GivenInput): void;
}) {
  const xt = useXt();
  const { t } = useTranslation();
  const [text, setText] = useState('');
  const [files, setFiles] = useState<File[]>([]);
  const ready = files.length > 0 || (!audio && text.trim().length > 0);
  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{xt('workflow_canvas.input_title')}</DialogTitle>
          <DialogDescription>
            {xt(audio ? 'workflow_canvas.input_audio' : 'workflow_canvas.input_text')}
          </DialogDescription>
        </DialogHeader>
        <form
          className="grid gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            if (!ready || busy) return;
            onRun(audio ? { audio: files } : files.length ? { documents: files } : { text });
          }}
        >
          {!audio && (
            <Textarea
              rows={6}
              value={text}
              disabled={files.length > 0}
              aria-label={xt('workflow_server.text_label')}
              onChange={(event) => setText(event.target.value)}
            />
          )}
          <label className="grid gap-1 text-sm">
            {xt(audio ? 'workflow_server.audio_label' : 'workflow_media.documents_label')}
            <input
              type="file"
              multiple
              accept={audio ? 'audio/*,video/*' : '.txt,.md,.epub,.pdf'}
              onChange={(event) => setFiles(Array.from(event.target.files ?? []))}
            />
          </label>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={onClose}>
              {t('common.cancel')}
            </Button>
            <Button type="submit" disabled={!ready || busy}>
              <PlayIcon aria-hidden="true" />
              {t('workflowRun.run')}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
