// XELTO fork (G3): the workflow library lives on the server, per user, in
// multi-user mode (/api/xelto/workflows, backend/xelto/user_data.py).
//
// Upstream keeps it in localStorage only: one browser, wiped when another user
// signs in there. Here the gate loads the user's server copy into localStorage
// before the editor mounts, so upstream's editor starts from it unchanged, and
// the editor's changes are sent back a moment after they stop. Only the
// definitions travel: `cleanup` names this browser's IndexedDB recordings and
// run results, which stay local. Desktop and single-user servers are untouched.
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { toast } from 'sonner';
import { WORKFLOW_STORAGE_KEY } from '@/features/workflows/workflow-model';
import { ApiError, apiJson } from '@/lib/api/client';
import { useXt } from './i18n';
import { useXeltoUser } from './session';
import { setXeltoServerSteps } from './workflow-tool-steps';

export const WORKFLOWS_PATH = '/api/xelto/workflows';
export const SYNC_DELAY_MS = 800;

type Library = Record<string, unknown>;
interface Remote {
  library: Library | null;
  revision: number;
}
/** What the server holds: its revision and, serialized, the library at that revision. */
interface SyncState {
  revision: number;
  synced: string | null;
  /** The editor's library as it is now (fork G2 reads the open workflow from it). */
  library?: Library;
  /** Save now; resolves once the server holds the current library (fork G2). */
  flush?: () => Promise<boolean>;
  listeners?: Set<() => void>;
}

const SyncContext = createContext<SyncState | null>(null);

/** The open workflow and a way to save it first, for the server-run panel (fork G2). */
export function useXeltoWorkflowServer(): {
  document: Record<string, unknown> | null;
  flush: () => Promise<boolean>;
} | null {
  const sync = useContext(SyncContext);
  const [, rerender] = useState(0);
  useEffect(() => {
    if (!sync) return;
    sync.listeners ??= new Set();
    const listener = () => rerender((n) => n + 1);
    sync.listeners.add(listener);
    return () => void sync.listeners?.delete(listener);
  }, [sync]);
  if (!sync?.library || !sync.flush) return null;
  const { activeId, documents } = sync.library as { activeId?: unknown; documents?: unknown };
  const document = Array.isArray(documents)
    ? (documents.find((item) => (item as { id?: unknown })?.id === activeId) as
        | Record<string, unknown>
        | undefined)
    : undefined;
  return { document: document ?? null, flush: sync.flush };
}

/** The part of the library that is shared across browsers. */
export function sharedPart(library: object): Library {
  const { cleanup: _local, ...shared } = library as Library;
  return shared;
}

/** Put the server copy where upstream's editor reads it, keeping this browser's cleanup queue. */
export function adoptIntoStorage(storage: Storage, remote: Library): void {
  let cleanup: unknown;
  try {
    cleanup = JSON.parse(storage.getItem(WORKFLOW_STORAGE_KEY) ?? 'null')?.cleanup;
  } catch {
    cleanup = undefined;
  }
  const shared = sharedPart(remote);
  storage.setItem(
    WORKFLOW_STORAGE_KEY,
    JSON.stringify(Array.isArray(cleanup) && cleanup.length ? { ...shared, cleanup } : shared),
  );
}

export function XeltoWorkflowsLoading() {
  const xt = useXt();
  return (
    <div
      role="status"
      className="flex h-full items-center justify-center p-6 text-sm text-muted-foreground"
    >
      {xt('workflows.loading')}
    </div>
  );
}

/** Wraps the workflow editor: loads the signed-in user's library before it mounts. */
export function XeltoWorkflowsGate({ children }: { children: ReactNode }) {
  const user = useXeltoUser();
  const xt = useXt();
  const sub = user?.sub ?? null;
  const [state, setState] = useState<SyncState | 'loading' | 'offline'>('loading');
  // A language switch must not reload the library under an open editor.
  const xtRef = useRef(xt);
  xtRef.current = xt;

  // Fork G2.3: steps that run only on the server (the Agent) are valid here.
  useEffect(() => {
    setXeltoServerSteps(sub !== null);
    return () => setXeltoServerSteps(false);
  }, [sub]);

  useEffect(() => {
    if (sub === null) return;
    let cancelled = false;
    setState('loading');
    apiJson<Remote>(WORKFLOWS_PATH).then(
      (remote) => {
        if (cancelled) return;
        if (remote.library) {
          try {
            adoptIntoStorage(window.localStorage, remote.library);
          } catch {
            // Blocked storage: the editor starts empty and the next save is refused as stale.
          }
        }
        setState({
          revision: remote.revision,
          synced: remote.library ? JSON.stringify(sharedPart(remote.library)) : null,
        });
      },
      () => {
        if (cancelled) return;
        // Edit locally this visit rather than block the page; nothing is sent back.
        toast.error(xtRef.current('workflows.sync_failed'));
        setState('offline');
      },
    );
    return () => {
      cancelled = true;
    };
  }, [sub]);

  if (sub === null || state === 'offline') return <>{children}</>;
  if (state === 'loading') return <XeltoWorkflowsLoading />;
  return <SyncContext.Provider value={state}>{children}</SyncContext.Provider>;
}

/**
 * Inside the editor: send the library to the server a moment after it stops
 * changing, and right away when the page hides or the editor closes. A save
 * based on an old revision (another tab saved first) is refused by the
 * server; the editor then takes the server's copy through `adopt`.
 */
export function useXeltoWorkflowSync(library: object, adopt: (remote: Library) => void): void {
  const sync = useContext(SyncContext);
  // Through a ref: a new translator must not count as the editor closing.
  const xt = useXt();
  const xtRef = useRef(xt);
  xtRef.current = xt;
  const latest = useRef(library);
  latest.current = library;
  const adoptRef = useRef(adopt);
  adoptRef.current = adopt;
  const busy = useRef(false);
  const again = useRef(false);

  const push = useCallback(
    async (keepalive = false): Promise<void> => {
      if (!sync) return;
      const body = JSON.stringify(sharedPart(latest.current));
      if (body === sync.synced) return;
      if (busy.current) {
        again.current = true;
        return;
      }
      busy.current = true;
      try {
        const saved = await apiJson<{ revision: number }>(WORKFLOWS_PATH, {
          method: 'PUT',
          keepalive,
          body: `{"library":${body},"base_revision":${sync.revision}}`,
        });
        sync.revision = saved.revision;
        sync.synced = body;
      } catch (error) {
        const remote = error instanceof ApiError ? (error.payload as Remote | null) : null;
        if (error instanceof ApiError && error.status === 409 && remote?.library) {
          sync.revision = remote.revision;
          sync.synced = JSON.stringify(sharedPart(remote.library));
          adoptRef.current(remote.library);
          toast.info(xtRef.current('workflows.conflict'));
        } else if (!keepalive) {
          toast.error(xtRef.current('workflows.sync_failed'));
        }
      } finally {
        busy.current = false;
        if (again.current) {
          again.current = false;
          void push();
        }
      }
    },
    [sync],
  );

  useEffect(() => {
    if (!sync) return;
    const timer = window.setTimeout(() => void push(), SYNC_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [library, sync, push]);

  // Fork G2: the server-run panel reads the open workflow and saves before a run.
  useEffect(() => {
    if (!sync) return;
    sync.library = library as Library;
    sync.flush = async () => {
      for (let attempt = 0; attempt < 20; attempt += 1) {
        if (!busy.current) await push();
        if (!busy.current && JSON.stringify(sharedPart(latest.current)) === sync.synced) return true;
        await new Promise((resolve) => window.setTimeout(resolve, 100));
      }
      return false;
    };
    for (const listener of sync.listeners ?? []) listener();
  }, [library, sync, push]);

  useEffect(() => {
    if (!sync) return;
    const onHide = () => void push(true);
    window.addEventListener('pagehide', onHide);
    return () => {
      window.removeEventListener('pagehide', onHide);
      void push();
    };
  }, [sync, push]);
}
