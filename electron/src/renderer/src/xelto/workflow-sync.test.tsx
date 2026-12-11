import { act, cleanup, render, renderHook, screen } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const mock = vi.hoisted(() => ({ apiJson: vi.fn(), toast: { error: vi.fn(), info: vi.fn() } }));
vi.mock('@/lib/api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/api/client')>()),
  apiJson: mock.apiJson,
}));
vi.mock('sonner', () => ({ toast: mock.toast }));
vi.mock('react-i18next', async (importOriginal) => ({
  ...(await importOriginal<typeof import('react-i18next')>()),
  useTranslation: () => ({ t: (key: string) => key }),
}));

import { WORKFLOW_STORAGE_KEY } from '@/features/workflows/workflow-model';
import { ApiError } from '@/lib/api/client';
import { XeltoUserContext, type XeltoUser } from './session';
import {
  SYNC_DELAY_MS,
  WORKFLOWS_PATH,
  XeltoWorkflowsGate,
  adoptIntoStorage,
  useXeltoWorkflowSync,
} from './workflow-sync';

const USER: XeltoUser = { sub: 's', username: 'u', name: '', email: '', roles: [], is_admin: false };
const doc = (name: string) => ({ version: 1, activeId: 'w1', documents: [{ id: 'w1', name }] });

function signedIn(user: XeltoUser | null, gate = true) {
  return ({ children }: { children: ReactNode }) => (
    <XeltoUserContext.Provider value={user}>
      {gate ? <XeltoWorkflowsGate>{children}</XeltoWorkflowsGate> : children}
    </XeltoUserContext.Provider>
  );
}

async function settle() {
  await act(async () => {
    await Promise.resolve();
  });
}

function puts() {
  return mock.apiJson.mock.calls.filter(([, init]) => init?.method === 'PUT');
}

beforeEach(() => {
  window.localStorage.clear();
  mock.apiJson.mockReset();
  mock.toast.error.mockReset();
  mock.toast.info.mockReset();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe('XeltoWorkflowsGate', () => {
  it('does nothing outside multi-user mode', () => {
    render(<div>editor</div>, { wrapper: signedIn(null) });
    expect(screen.getByText('editor')).toBeTruthy();
    expect(mock.apiJson).not.toHaveBeenCalled();
  });

  it('loads the server copy into storage before the editor mounts', async () => {
    window.localStorage.setItem(
      WORKFLOW_STORAGE_KEY,
      JSON.stringify({ ...doc('local'), cleanup: [{ media: ['m1'], runs: [] }] }),
    );
    mock.apiJson.mockResolvedValueOnce({ library: doc('server'), revision: 3 });
    const seen: unknown[] = [];
    function Editor() {
      seen.push(JSON.parse(window.localStorage.getItem(WORKFLOW_STORAGE_KEY)!));
      return <div>editor</div>;
    }
    render(<Editor />, { wrapper: signedIn(USER) });
    expect(screen.queryByText('editor')).toBeNull(); // still loading
    await settle();
    expect(screen.getByText('editor')).toBeTruthy();
    expect(seen[0]).toEqual({ ...doc('server'), cleanup: [{ media: ['m1'], runs: [] }] });
    expect(mock.apiJson).toHaveBeenCalledWith(WORKFLOWS_PATH);
  });

  it('falls back to local editing when the server cannot be reached', async () => {
    mock.apiJson.mockRejectedValueOnce(new ApiError(0, 'down'));
    render(<div>editor</div>, { wrapper: signedIn(USER) });
    await settle();
    expect(screen.getByText('editor')).toBeTruthy();
    expect(mock.toast.error).toHaveBeenCalledWith('workflows.sync_failed');
  });
});

describe('useXeltoWorkflowSync', () => {
  async function mountSynced(server: { library: unknown; revision: number }, initial: object) {
    mock.apiJson.mockResolvedValueOnce(server);
    const adopt = vi.fn();
    const view = renderHook(({ library }) => useXeltoWorkflowSync(library, adopt), {
      initialProps: { library: initial },
      wrapper: signedIn(USER),
    });
    await settle();
    vi.useFakeTimers();
    return { ...view, adopt };
  }

  it('uploads the local library once when the server has none', async () => {
    const { rerender } = await mountSynced({ library: null, revision: 0 }, doc('mine'));
    rerender({ library: doc('mine') });
    mock.apiJson.mockResolvedValueOnce({ revision: 1 });
    await act(async () => {
      vi.advanceTimersByTime(SYNC_DELAY_MS);
    });
    expect(puts()).toHaveLength(1);
    expect(JSON.parse(puts()[0][1].body)).toEqual({ library: doc('mine'), base_revision: 0 });
  });

  it('sends nothing when the library equals the server copy', async () => {
    await mountSynced({ library: doc('same'), revision: 2 }, doc('same'));
    await act(async () => {
      vi.advanceTimersByTime(SYNC_DELAY_MS * 2);
    });
    expect(puts()).toHaveLength(0);
  });

  it('sends a burst of edits as one save, without the local cleanup queue', async () => {
    const { rerender } = await mountSynced({ library: doc('a'), revision: 2 }, doc('a'));
    for (const name of ['b', 'c', 'd']) rerender({ library: { ...doc(name), cleanup: [] } });
    mock.apiJson.mockResolvedValueOnce({ revision: 3 });
    await act(async () => {
      vi.advanceTimersByTime(SYNC_DELAY_MS);
    });
    expect(puts()).toHaveLength(1);
    expect(JSON.parse(puts()[0][1].body)).toEqual({ library: doc('d'), base_revision: 2 });
  });

  it('takes the server copy when another tab saved first', async () => {
    const { rerender, adopt } = await mountSynced({ library: doc('a'), revision: 2 }, doc('a'));
    rerender({ library: doc('mine') });
    mock.apiJson.mockRejectedValueOnce(
      new ApiError(409, 'conflict', { library: doc('theirs'), revision: 5 }),
    );
    await act(async () => {
      vi.advanceTimersByTime(SYNC_DELAY_MS);
    });
    expect(adopt).toHaveBeenCalledWith(doc('theirs'));
    expect(mock.toast.info).toHaveBeenCalledWith('workflows.conflict');

    rerender({ library: doc('next') });
    mock.apiJson.mockResolvedValueOnce({ revision: 6 });
    await act(async () => {
      vi.advanceTimersByTime(SYNC_DELAY_MS);
    });
    expect(JSON.parse(puts().at(-1)![1].body).base_revision).toBe(5);
  });

  it('saves right away when the page hides', async () => {
    const { rerender } = await mountSynced({ library: doc('a'), revision: 1 }, doc('a'));
    rerender({ library: doc('b') });
    mock.apiJson.mockResolvedValueOnce({ revision: 2 });
    await act(async () => {
      window.dispatchEvent(new Event('pagehide'));
    });
    expect(puts()).toHaveLength(1);
    expect(puts()[0][1].keepalive).toBe(true);
  });

  it('does nothing outside multi-user mode', async () => {
    renderHook(() => useXeltoWorkflowSync(doc('a'), vi.fn()), { wrapper: signedIn(null, false) });
    vi.useFakeTimers();
    await act(async () => {
      vi.advanceTimersByTime(SYNC_DELAY_MS * 2);
    });
    expect(mock.apiJson).not.toHaveBeenCalled();
  });
});

describe('adoptIntoStorage', () => {
  it('never stores a server-sent cleanup queue', () => {
    adoptIntoStorage(window.localStorage, { ...doc('x'), cleanup: [{ media: ['other'], runs: [] }] });
    expect(JSON.parse(window.localStorage.getItem(WORKFLOW_STORAGE_KEY)!)).toEqual(doc('x'));
  });
});
