// XELTO fork (G2): run the open workflow on the server, follow its runs, and
// manage its webhook. Multi-user mode only: outside it there is no server
// copy of the workflow (xelto/workflow-sync.tsx) and this renders nothing.
//
// The server runs the saved copy, so the panel saves first. Runs and their
// outputs live on the server (backend/xelto/workflows); nothing here touches
// the editor's own browser-side runs.
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { CheckIcon, CopyIcon, ServerIcon } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Textarea } from '@/components/ui/textarea';
import { ApiError, absoluteApiBase, apiFetch, apiJson, apiPath } from '@/lib/api/client';
import { useXt } from './i18n';
import { useXeltoWorkflowServer } from './workflow-sync';

export const POLL_MS = 2000;

export interface ServerRunItem {
  name: string;
  state: 'ready' | 'running' | 'done' | 'failed' | 'cancelled';
  error?: string;
  output?: { kind: 'text'; text: string } | { kind: 'audio'; url: string };
}
export interface ServerRun {
  id: string;
  status: 'queued' | 'running' | 'done' | 'failed' | 'cancelled';
  error: string | null;
  items: ServerRunItem[];
  created_at: number;
}
interface HookState {
  active: boolean;
  created_at: number | null;
}

const LIVE = new Set(['queued', 'running']);
const base = (id: string) => `/api/xelto/workflows/${encodeURIComponent(id)}`;

/** A full URL for a path the server returned, for curl and copy. */
export function publicUrl(path: string): string {
  const api = absoluteApiBase().replace(/\/+$/, '');
  return `${api}${path}`;
}

export function curlExample(url: string, audio: boolean): string {
  return audio
    ? `curl -X POST -F "audio=@clip.wav" ${url}`
    : `curl -X POST -H "Content-Type: application/json" -d '{"text": "Hello"}' ${url}`;
}

function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      type="button"
      size="icon-xs"
      variant="ghost"
      aria-label={label}
      title={label}
      onClick={() =>
        void navigator.clipboard.writeText(text).then(() => {
          setCopied(true);
          window.setTimeout(() => setCopied(false), 1500);
        })
      }
    >
      {copied ? <CheckIcon aria-hidden="true" /> : <CopyIcon aria-hidden="true" />}
    </Button>
  );
}

function RunError({ error }: { error: string }) {
  const { t, i18n } = useTranslation();
  // Step codes are the editor's own (workflowRun.*); anything else is the server's text.
  return <span>{error.startsWith('workflowRun.') && i18n.exists(error) ? t(error) : error}</span>;
}

export function XeltoServerRunButton() {
  const server = useXeltoWorkflowServer();
  const xt = useXt();
  const [open, setOpen] = useState(false);
  if (!server?.document) return null;
  return (
    <>
      <Button
        type="button"
        size="sm"
        variant="outline"
        title={xt('workflow_server.button_hint')}
        onClick={() => setOpen(true)}
      >
        <ServerIcon aria-hidden="true" />
        {xt('workflow_server.button')}
      </Button>
      {open && (
        <ServerRunDialog
          document={server.document}
          flush={server.flush}
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}

function ServerRunDialog({
  document,
  flush,
  onClose,
}: {
  document: Record<string, unknown>;
  flush: () => Promise<boolean>;
  onClose: () => void;
}) {
  const xt = useXt();
  const id = String(document.id);
  const steps = Array.isArray(document.steps) ? (document.steps as { kind?: string }[]) : [];
  const takesAudio = steps.some((step) => step.kind === 'audio');
  const [text, setText] = useState('');
  const [files, setFiles] = useState<File[]>([]);
  const [runs, setRuns] = useState<ServerRun[]>([]);
  const [hook, setHook] = useState<HookState | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const refresh = useCallback(async () => {
    try {
      const listed = await apiJson<{ runs: ServerRun[] }>(`${base(id)}/runs`);
      setRuns(listed.runs);
    } catch {
      // The next poll tries again; the dialog stays usable.
    }
  }, [id]);

  useEffect(() => {
    void refresh();
    apiJson<HookState>(`${base(id)}/hook`).then(setHook, () => setHook(null));
  }, [id, refresh]);

  const live = runs.some((run) => LIVE.has(run.status));
  useEffect(() => {
    if (!live) return;
    const timer = window.setInterval(() => void refresh(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [live, refresh]);

  const fail = (error: unknown) => {
    const detail = error instanceof ApiError ? error.detail : String(error);
    toast.error(
      detail.startsWith('workflowRun.') ? xt('workflow_server.invalid') : detail || xt('workflow_server.failed'),
    );
  };

  const start = async () => {
    setBusy(true);
    try {
      if (!(await flush())) throw new Error(xt('workflow_server.not_saved'));
      let body: BodyInit;
      if (takesAudio) {
        const form = new FormData();
        for (const file of files) form.append('audio', file, file.name);
        body = form;
      } else body = JSON.stringify(text.trim() ? { text } : {});
      await apiJson(`${base(id)}/run`, { method: 'POST', body });
      setText('');
      setFiles([]);
      if (fileInput.current) fileInput.current.value = '';
      await refresh();
    } catch (error) {
      fail(error);
    } finally {
      setBusy(false);
    }
  };

  const cancel = async (run: ServerRun) => {
    try {
      await apiJson(`/api/xelto/runs/${run.id}/cancel`, { method: 'POST' });
      await refresh();
    } catch (error) {
      fail(error);
    }
  };

  const issue = async () => {
    try {
      await flush();
      const issued = await apiJson<{ token: string; url: string }>(`${base(id)}/hook`, {
        method: 'POST',
      });
      setToken(publicUrl(issued.url));
      setHook({ active: true, created_at: Date.now() / 1000 });
    } catch (error) {
      fail(error);
    }
  };

  const revoke = async () => {
    try {
      await apiFetch(`${base(id)}/hook`, { method: 'DELETE' });
      setToken(null);
      setHook({ active: false, created_at: null });
    } catch (error) {
      fail(error);
    }
  };

  return (
    <Dialog open onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{xt('workflow_server.title')}</DialogTitle>
          <DialogDescription>{xt('workflow_server.description')}</DialogDescription>
        </DialogHeader>

        <section className="grid gap-2" aria-label={xt('workflow_server.run_heading')}>
          <h3 className="text-sm font-medium">{xt('workflow_server.run_heading')}</h3>
          {takesAudio ? (
            <input
              ref={fileInput}
              type="file"
              accept="audio/*,video/*"
              multiple
              aria-label={xt('workflow_server.audio_label')}
              onChange={(event) => setFiles(Array.from(event.target.files ?? []))}
            />
          ) : (
            <Textarea
              value={text}
              rows={3}
              aria-label={xt('workflow_server.text_label')}
              placeholder={xt('workflow_server.text_placeholder')}
              onChange={(event) => setText(event.target.value)}
            />
          )}
          <div>
            <Button
              type="button"
              size="sm"
              disabled={busy || (takesAudio && !files.length)}
              onClick={() => void start()}
            >
              {xt('workflow_server.run')}
            </Button>
          </div>
        </section>

        <section className="grid gap-2" aria-label={xt('workflow_server.runs_heading')}>
          <h3 className="text-sm font-medium">{xt('workflow_server.runs_heading')}</h3>
          {!runs.length && (
            <p className="text-sm text-muted-foreground">{xt('workflow_server.no_runs')}</p>
          )}
          <ul className="grid gap-2">
            {runs.map((run) => (
              <li key={run.id} className="rounded-md border p-2 text-sm">
                <div className="flex items-center justify-between gap-2">
                  <span>
                    {new Date(run.created_at * 1000).toLocaleString()} ·{' '}
                    {xt(`workflow_server.status_${run.status}`)}
                  </span>
                  {LIVE.has(run.status) && (
                    <Button type="button" size="xs" variant="ghost" onClick={() => void cancel(run)}>
                      {xt('workflow_server.cancel')}
                    </Button>
                  )}
                </div>
                {run.error && (
                  <p className="text-destructive">
                    <RunError error={run.error} />
                  </p>
                )}
                {run.items.map((item, index) => (
                  <div key={index} className="mt-1 grid gap-1">
                    <span className="text-muted-foreground">
                      {item.name} · {xt(`workflow_server.status_${item.state === 'ready' ? 'queued' : item.state}`)}
                    </span>
                    {item.output?.kind === 'audio' && (
                      <audio controls preload="none" src={apiPath(item.output.url)} />
                    )}
                    {item.output?.kind === 'text' && (
                      <p className="whitespace-pre-wrap">{item.output.text}</p>
                    )}
                  </div>
                ))}
              </li>
            ))}
          </ul>
        </section>

        <section className="grid gap-2" aria-label={xt('workflow_server.hook_heading')}>
          <h3 className="text-sm font-medium">{xt('workflow_server.hook_heading')}</h3>
          <p className="text-sm text-muted-foreground">{xt('workflow_server.hook_description')}</p>
          {token && (
            <div className="grid gap-1 rounded-md border p-2 text-xs" role="status">
              <p className="font-medium">{xt('workflow_server.hook_once')}</p>
              <div className="flex items-center gap-1">
                <code className="break-all">{token}</code>
                <CopyButton text={token} label={xt('workflow_server.copy')} />
              </div>
              <div className="flex items-center gap-1">
                <code className="break-all">{curlExample(token, takesAudio)}</code>
                <CopyButton text={curlExample(token, takesAudio)} label={xt('workflow_server.copy')} />
              </div>
              <p className="text-muted-foreground">{xt('workflow_server.hook_poll')}</p>
            </div>
          )}
          {hook?.active && !token && (
            <p className="text-sm">{xt('workflow_server.hook_active')}</p>
          )}
          <div className="flex gap-2">
            <Button type="button" size="sm" variant="outline" onClick={() => void issue()}>
              {hook?.active ? xt('workflow_server.hook_rotate') : xt('workflow_server.hook_create')}
            </Button>
            {hook?.active && (
              <Button type="button" size="sm" variant="ghost" onClick={() => void revoke()}>
                {xt('workflow_server.hook_revoke')}
              </Button>
            )}
          </div>
        </section>
      </DialogContent>
    </Dialog>
  );
}
