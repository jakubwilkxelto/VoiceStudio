// XELTO fork (G5.3): the run history of server workflows, like n8n's
// executions: every run of the signed-in user (from the panel, a webhook or the
// API), filtered by status and workflow, with each clip's step timeline, errors
// and results. Runs the browser's own "Run" button makes stay out: they never
// reach the server. Data: GET /api/xelto/runs (backend/xelto/workflows).
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { DownloadIcon } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { ApiError, apiFetch, apiJson, apiPath } from '@/lib/api/client';
import { useXt } from './i18n';
import type { RunMode, RunResult } from './workflow-canvas-model';
import { XeltoResults } from './workflow-node-result';
import { POLL_MS, RunError, type ServerRun, type ServerRunItem } from './workflow-server-run';

export interface TraceEntry {
  step: string;
  kind?: string;
  started: number;
  ms?: number;
  state: 'running' | 'done' | 'failed' | 'cancelled';
  /** Taken from an earlier run (fork G6.1). */
  reused?: boolean;
}
export type HistoryItem = ServerRunItem & {
  trace?: TraceEntry[];
  /** Every result of a clip with parallel branches (fork G6.3); `output` is the first. */
  outputs?: RunResult[];
  started?: number;
  finished?: number;
};
export type HistoryRun = Omit<ServerRun, 'items'> & {
  workflow_id: string;
  workflow_name?: string | null;
  trigger?: 'editor' | 'api' | 'webhook' | null;
  updated_at: number;
  mode?: RunMode | null;
  items: HistoryItem[];
};

const STATUSES = ['queued', 'running', 'done', 'failed', 'cancelled'] as const;
const LIVE = new Set(['queued', 'running']);
const PAGE = 50;

/** "1.2 s", "3 min 4 s": how long something took. */
export function duration(ms: number): string {
  if (ms < 1000) return `${ms} ms`;
  const seconds = ms / 1000;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const minutes = Math.floor(seconds / 60);
  return `${minutes} min ${Math.round(seconds % 60)} s`;
}

function runTime(run: HistoryRun): number | null {
  return LIVE.has(run.status) ? null : Math.max(0, Math.round((run.updated_at - run.created_at) * 1000));
}

export function useRunHistory(status: string, workflow: string, open: boolean) {
  const [runs, setRuns] = useState<HistoryRun[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [loaded, setLoaded] = useState(false);
  const query = useCallback(
    (before?: number) => {
      const params = new URLSearchParams({ limit: String(PAGE) });
      if (status) params.set('status', status);
      if (workflow) params.set('workflow', workflow);
      if (before !== undefined) params.set('before', String(before));
      return apiJson<{ runs: HistoryRun[]; next: number | null }>(`/api/xelto/runs?${params}`);
    },
    [status, workflow],
  );
  const refresh = useCallback(async () => {
    try {
      const page = await query();
      // Keep the older pages already loaded; the first page replaces itself.
      setRuns((current) => {
        const fresh = new Set(page.runs.map((run) => run.id));
        const oldest = page.runs.at(-1)?.created_at ?? Infinity;
        return [...page.runs, ...current.filter((run) => !fresh.has(run.id) && run.created_at < oldest)];
      });
      setNext((current) => (current === null ? page.next : current));
    } catch {
      // The next poll tries again.
    } finally {
      setLoaded(true);
    }
  }, [query]);
  useEffect(() => {
    if (!open) return;
    setRuns([]);
    setNext(null);
    setLoaded(false);
    void query().then(
      (page) => {
        setRuns(page.runs);
        setNext(page.next);
        setLoaded(true);
      },
      () => setLoaded(true),
    );
  }, [open, query]);
  const live = runs.some((run) => LIVE.has(run.status));
  useEffect(() => {
    if (!open || !live) return;
    const timer = window.setInterval(() => void refresh(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [open, live, refresh]);
  const more = async () => {
    if (next === null) return;
    const page = await query(next);
    setRuns((current) => [...current, ...page.runs.filter((run) => !current.some((c) => c.id === run.id))]);
    setNext(page.next);
  };
  const remove = (id: string) => setRuns((current) => current.filter((run) => run.id !== id));
  return { runs, loaded, hasMore: next !== null, more, refresh, remove };
}

export function XeltoRunHistory({
  open,
  onClose,
  workflows,
  onOpenWorkflow,
}: {
  open: boolean;
  onClose: () => void;
  /** The user's workflows, for the filter and "Open workflow". */
  workflows: { id: string; name: string }[];
  onOpenWorkflow: (id: string) => void;
}) {
  const xt = useXt();
  const [status, setStatus] = useState('');
  const [workflow, setWorkflow] = useState('');
  const [chosen, setChosen] = useState<string | null>(null);
  const history = useRunHistory(status, workflow, open);
  const run = history.runs.find((item) => item.id === chosen) ?? history.runs[0] ?? null;
  const fail = (error: unknown) => toast.error(error instanceof ApiError ? error.detail : String(error));
  const cancel = async (target: HistoryRun) => {
    try {
      await apiJson(`/api/xelto/runs/${target.id}/cancel`, { method: 'POST' });
      await history.refresh();
    } catch (error) {
      fail(error);
    }
  };
  const remove = async (target: HistoryRun) => {
    try {
      await apiFetch(`/api/xelto/runs/${target.id}`, { method: 'DELETE' });
      history.remove(target.id);
      setChosen(null);
    } catch (error) {
      fail(error);
    }
  };
  const nameOf = (target: HistoryRun) =>
    workflows.find((item) => item.id === target.workflow_id)?.name ||
    target.workflow_name ||
    xt('workflow_history.deleted_workflow');
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-h-[90vh] overflow-hidden sm:max-w-5xl">
        <DialogHeader>
          <DialogTitle>{xt('workflow_history.title')}</DialogTitle>
          <DialogDescription>{xt('workflow_history.description')}</DialogDescription>
        </DialogHeader>
        <div className="flex flex-wrap gap-2 text-sm">
          <select
            className="h-8 rounded-md border bg-transparent px-2"
            aria-label={xt('workflow_history.filter_status')}
            value={status}
            onChange={(event) => setStatus(event.target.value)}
          >
            <option value="">{xt('workflow_history.all_statuses')}</option>
            {STATUSES.map((value) => (
              <option key={value} value={value}>
                {xt(`workflow_server.status_${value}`)}
              </option>
            ))}
          </select>
          <select
            className="h-8 rounded-md border bg-transparent px-2"
            aria-label={xt('workflow_history.filter_workflow')}
            value={workflow}
            onChange={(event) => setWorkflow(event.target.value)}
          >
            <option value="">{xt('workflow_history.all_workflows')}</option>
            {workflows.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </select>
        </div>
        <div className="grid min-h-0 gap-3 sm:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
          <ul className="grid max-h-[60vh] content-start gap-1 overflow-y-auto pr-1" aria-label={xt('workflow_history.list')}>
            {history.loaded && !history.runs.length && (
              <li className="text-sm text-muted-foreground">{xt('workflow_history.empty')}</li>
            )}
            {history.runs.map((item) => {
              const took = runTime(item);
              return (
                <li key={item.id}>
                  <button
                    type="button"
                    aria-current={run?.id === item.id ? 'true' : undefined}
                    className={`grid w-full gap-0.5 rounded-md border p-2 text-left text-sm ${run?.id === item.id ? 'border-primary bg-accent' : ''}`}
                    onClick={() => setChosen(item.id)}
                  >
                    <span className="flex items-center justify-between gap-2">
                      <span className="truncate font-medium">{nameOf(item)}</span>
                      <span className={`text-xs ${item.status === 'failed' ? 'text-destructive' : 'text-muted-foreground'}`}>
                        {xt(`workflow_server.status_${item.status}`)}
                      </span>
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {new Date(item.created_at * 1000).toLocaleString()}
                      {' · '}
                      {xt(item.mode === 'step' ? 'workflow_history.one_step' : `workflow_history.trigger_${item.trigger ?? 'unknown'}`)}
                      {took !== null && ` · ${duration(took)}`}
                      {' · '}
                      {xt('workflow_history.clips', { count: item.items.length })}
                    </span>
                  </button>
                </li>
              );
            })}
            {history.hasMore && (
              <li>
                <Button type="button" size="xs" variant="ghost" onClick={() => void history.more()}>
                  {xt('workflow_history.more')}
                </Button>
              </li>
            )}
          </ul>
          <div className="max-h-[60vh] overflow-y-auto">
            {run ? (
              <RunDetails
                run={run}
                name={nameOf(run)}
                canOpen={workflows.some((item) => item.id === run.workflow_id)}
                onOpen={() => {
                  onOpenWorkflow(run.workflow_id);
                  onClose();
                }}
                onCancel={() => void cancel(run)}
                onDelete={() => void remove(run)}
              />
            ) : null}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function RunDetails({
  run,
  name,
  canOpen,
  onOpen,
  onCancel,
  onDelete,
}: {
  run: HistoryRun;
  name: string;
  canOpen: boolean;
  onOpen: () => void;
  onCancel: () => void;
  onDelete: () => void;
}) {
  const { t } = useTranslation();
  const xt = useXt();
  const live = LIVE.has(run.status);
  return (
    <section className="grid gap-3 text-sm" aria-label={xt('workflow_history.details')}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="grid gap-0.5">
          <strong>{name}</strong>
          <span className="text-xs text-muted-foreground">
            {new Date(run.created_at * 1000).toLocaleString()} · {xt(`workflow_server.status_${run.status}`)}
          </span>
        </div>
        <div className="flex gap-1">
          {canOpen && (
            <Button type="button" size="xs" variant="ghost" onClick={onOpen}>
              {xt('workflow_history.open_workflow')}
            </Button>
          )}
          {live ? (
            <Button type="button" size="xs" variant="ghost" onClick={onCancel}>
              {xt('workflow_server.cancel')}
            </Button>
          ) : (
            <Button type="button" size="xs" variant="ghost" onClick={onDelete}>
              {xt('workflow_history.delete')}
            </Button>
          )}
        </div>
      </div>
      {run.error && (
        <p className="text-destructive">
          <RunError error={run.error} />
        </p>
      )}
      {run.items.map((item, index) => (
        <div key={index} className="grid gap-1 rounded-md border p-2">
          <span className="flex items-center justify-between gap-2">
            <span className="font-medium">{item.name}</span>
            <span className="text-xs text-muted-foreground">
              {xt(`workflow_server.status_${item.state === 'ready' ? 'queued' : item.state}`)}
              {item.started && item.finished ? ` · ${duration(Math.round((item.finished - item.started) * 1000))}` : ''}
            </span>
          </span>
          {!!item.trace?.length && (
            <ol className="grid gap-0.5" aria-label={xt('workflow_history.steps')}>
              {item.trace.map((entry, at) => (
                <li key={`${entry.step}-${at}`} className="flex items-center justify-between gap-2 text-xs">
                  <span className={entry.state === 'failed' ? 'text-destructive' : ''}>
                    {at + 1}. {entry.kind ? t(`workflows.step_${entry.kind}`) : entry.step}
                  </span>
                  <span className="text-muted-foreground">
                    {xt(entry.reused ? 'workflow_canvas.reused' : `workflow_history.step_${entry.state}`)}
                    {!entry.reused && entry.ms !== undefined && ` · ${duration(entry.ms)}`}
                  </span>
                </li>
              ))}
            </ol>
          )}
          {item.error && (
            <p className="text-xs text-destructive">
              <RunError error={item.error} />
            </p>
          )}
          {item.outputs && <XeltoResults results={item.outputs} />}
          {!item.outputs && item.output?.kind === 'audio' && (
            <div className="flex items-center gap-2">
              <audio controls preload="none" src={apiPath(item.output.url)} className="min-w-0 flex-1" />
              <a
                className="grid size-6 place-items-center rounded-md hover:bg-accent"
                href={apiPath(item.output.url)}
                download
                aria-label={xt('workflow_media.export_download')}
                title={xt('workflow_media.export_download')}
              >
                <DownloadIcon size={14} aria-hidden="true" />
              </a>
            </div>
          )}
          {!item.outputs && item.output?.kind === 'text' && <p className="whitespace-pre-wrap">{item.output.text}</p>}
        </div>
      ))}
    </section>
  );
}
