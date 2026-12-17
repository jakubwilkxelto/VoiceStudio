// XELTO fork (G2, G6.2): the open workflow's webhook, and the secrets and MCP
// servers its steps connect with. Multi-user mode only: outside it there is no
// server copy of the workflow (xelto/workflow-sync.tsx) and this renders nothing.
// Runs start from the canvas (xelto/workflow-canvas-run.tsx); they and their
// outputs live on the server (backend/xelto/workflows).
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { CheckIcon, CopyIcon, WebhookIcon } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { ApiError, absoluteApiBase, apiFetch, apiJson } from '@/lib/api/client';
import { useXt } from './i18n';
import { useXeltoWorkflowServer } from './workflow-sync';
import { XeltoOutboundOff } from './workflow-http-step';
import { XeltoMcpServers } from './workflow-tool-steps';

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

const base = (id: string) => `/api/xelto/workflows/${encodeURIComponent(id)}`;

/** A full URL for a path the server returned, for curl and copy. */
export function publicUrl(path: string): string {
  const api = absoluteApiBase().replace(/\/+$/, '');
  return `${api}${path}`;
}

export function curlExample(url: string, audio: boolean, book = false): string {
  if (audio) return `curl -X POST -F "audio=@clip.wav" ${url}`;
  // Fork G4.2: a workflow with an audiobook step takes whole documents.
  if (book) return `curl -X POST -F "document=@book.epub" ${url}`;
  return `curl -X POST -H "Content-Type: application/json" -d '{"text": "Hello"}' ${url}`;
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

export function RunError({ error }: { error: string }) {
  const { t, i18n } = useTranslation();
  // Step codes are the editor's own (workflowRun.*); anything else is the server's text.
  return <span>{error.startsWith('workflowRun.') && i18n.exists(error) ? t(error) : error}</span>;
}

const OPEN_PANEL = 'xelto:webhook-panel';

/** Opens the panel once the workflow being made is the open one (fork G6.5). */
export function openXeltoWebhookPanel(): void {
  window.setTimeout(() => window.dispatchEvent(new Event(OPEN_PANEL)), 300);
}

export function XeltoServerRunButton() {
  const server = useXeltoWorkflowServer();
  const xt = useXt();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const show = () => setOpen(true);
    window.addEventListener(OPEN_PANEL, show);
    return () => window.removeEventListener(OPEN_PANEL, show);
  }, []);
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
        <WebhookIcon aria-hidden="true" />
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
  const makesBook = steps.some((step) => step.kind === 'audiobook');
  const [hook, setHook] = useState<HookState | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [signing, setSigning] = useState<string | null>(null);

  useEffect(() => {
    apiJson<HookState>(`${base(id)}/hook`).then(setHook, () => setHook(null));
  }, [id]);

  const fail = (error: unknown) => {
    const detail = error instanceof ApiError ? error.detail : String(error);
    toast.error(detail || xt('workflow_server.failed'));
  };

  const issue = async () => {
    try {
      await flush();
      const issued = await apiJson<{ token: string; url: string; signing_secret?: string }>(
        `${base(id)}/hook`,
        { method: 'POST' },
      );
      setToken(publicUrl(issued.url));
      setSigning(issued.signing_secret ?? null);
      setHook({ active: true, created_at: Date.now() / 1000 });
    } catch (error) {
      fail(error);
    }
  };

  const revoke = async () => {
    try {
      await apiFetch(`${base(id)}/hook`, { method: 'DELETE' });
      setToken(null);
      setSigning(null);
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
                <code className="break-all">{curlExample(token, takesAudio, makesBook)}</code>
                <CopyButton text={curlExample(token, takesAudio, makesBook)} label={xt('workflow_server.copy')} />
              </div>
              <p className="text-muted-foreground">{xt('workflow_server.hook_poll')}</p>
              {signing && (
                <>
                  <p>{xt('workflow_server.signing_secret')}</p>
                  <div className="flex items-center gap-1">
                    <code className="break-all">{signing}</code>
                    <CopyButton text={signing} label={xt('workflow_server.copy')} />
                  </div>
                </>
              )}
              <p className="text-muted-foreground">{xt('workflow_server.callback_hint')}</p>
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
        <XeltoSecrets />
        <XeltoMcpServers />
      </DialogContent>
    </Dialog>
  );
}

interface SecretName {
  name: string;
  updated_at: number;
}

/** The user's secrets for HTTP tool steps (fork G2.2): names only, values go one way. */
export function XeltoSecrets() {
  const xt = useXt();
  const [names, setNames] = useState<SecretName[]>([]);
  const [name, setName] = useState('');
  const [value, setValue] = useState('');
  const refresh = useCallback(async () => {
    try {
      setNames((await apiJson<{ secrets: SecretName[] }>('/api/xelto/secrets')).secrets);
    } catch {
      setNames([]);
    }
  }, []);
  useEffect(() => {
    void refresh();
  }, [refresh]);
  const valid = /^[A-Z0-9_]{1,64}$/.test(name) && value.length > 0 && value.length <= 4096;
  const save = async () => {
    try {
      await apiFetch(`/api/xelto/secrets/${name}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ value }),
      });
      setName('');
      setValue('');
      toast.success(xt('workflow_server.secret_saved'));
      await refresh();
    } catch (error) {
      toast.error(error instanceof ApiError ? error.detail : String(error));
    }
  };
  const remove = async (secret: string) => {
    try {
      await apiFetch(`/api/xelto/secrets/${secret}`, { method: 'DELETE' });
      await refresh();
    } catch (error) {
      toast.error(error instanceof ApiError ? error.detail : String(error));
    }
  };
  return (
    <section className="grid gap-2" aria-label={xt('workflow_server.secrets_heading')}>
      <h3 className="text-sm font-medium">{xt('workflow_server.secrets_heading')}</h3>
      <p className="text-sm text-muted-foreground">{xt('workflow_server.secrets_description', { example: '{{secret.NAME}}' })}</p>
      <XeltoOutboundOff />
      {!names.length && <p className="text-sm text-muted-foreground">{xt('workflow_server.no_secrets')}</p>}
      <ul className="grid gap-1">
        {names.map((secret) => (
          <li key={secret.name} className="flex items-center justify-between gap-2 text-sm">
            <code>{secret.name}</code>
            <Button type="button" size="xs" variant="ghost" onClick={() => void remove(secret.name)}>
              {xt('workflow_server.secret_remove')}
            </Button>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-2">
        <Input
          className="w-40"
          aria-label={xt('workflow_server.secret_name')}
          placeholder="API_KEY"
          value={name}
          onChange={(event) => setName(event.target.value.toUpperCase().replace(/[^A-Z0-9_]/g, '_'))}
        />
        <Input
          className="min-w-0 flex-1"
          type="password"
          autoComplete="off"
          aria-label={xt('workflow_server.secret_value')}
          value={value}
          onChange={(event) => setValue(event.target.value)}
        />
        <Button type="button" size="sm" disabled={!valid} onClick={() => void save()}>
          {xt('workflow_server.secret_save')}
        </Button>
      </div>
    </section>
  );
}
