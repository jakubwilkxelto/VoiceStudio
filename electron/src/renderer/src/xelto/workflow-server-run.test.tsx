import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { useState, type ReactNode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const mock = vi.hoisted(() => ({
  apiJson: vi.fn(),
  apiFetch: vi.fn(),
  toast: { error: vi.fn(), info: vi.fn() },
}));
vi.mock('@/lib/api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/api/client')>()),
  apiJson: mock.apiJson,
  apiFetch: mock.apiFetch,
}));
vi.mock('sonner', () => ({ toast: mock.toast }));
vi.mock('react-i18next', async (importOriginal) => ({
  ...(await importOriginal<typeof import('react-i18next')>()),
  useTranslation: () => ({ t: (key: string) => key, i18n: { exists: () => false } }),
}));

import { XeltoUserContext, type XeltoUser } from './session';
import { XeltoWorkflowsGate, useXeltoWorkflowSync } from './workflow-sync';
import { XeltoServerRunButton, curlExample } from './workflow-server-run';

const USER: XeltoUser = { sub: 's', username: 'u', name: '', email: '', roles: [], is_admin: false };
const textDoc = { id: 'w1', name: 'Speech', steps: [{ id: 'a', kind: 'start' }], connections: [] };

function Editor({ document }: { document: object }) {
  const [library] = useState({ version: 1, activeId: (document as { id: string }).id, documents: [document] });
  useXeltoWorkflowSync(library, () => {});
  return <XeltoServerRunButton />;
}

function wrapper(user: XeltoUser | null) {
  return ({ children }: { children: ReactNode }) => (
    <XeltoUserContext.Provider value={user}>
      <XeltoWorkflowsGate>{children}</XeltoWorkflowsGate>
    </XeltoUserContext.Provider>
  );
}

async function settle() {
  await act(async () => {
    for (let i = 0; i < 5; i += 1) await Promise.resolve();
  });
}

function route(handlers: Record<string, unknown>) {
  mock.apiJson.mockImplementation(async (path: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${path}`;
    if (key in handlers) return handlers[key];
    throw new Error(`unexpected ${key}`);
  });
}

beforeEach(() => {
  window.localStorage.clear();
  mock.apiJson.mockReset();
  mock.apiFetch.mockReset();
  mock.toast.error.mockReset();
});

afterEach(() => cleanup());

describe('XeltoServerRunButton', () => {
  it('renders nothing outside multi-user mode', () => {
    render(<Editor document={textDoc} />, { wrapper: wrapper(null) });
    expect(screen.queryByText('workflow_server.button')).toBeNull();
  });

  it('shows a new webhook address once, and turns it off', async () => {
    const library = { version: 1, activeId: 'w1', documents: [textDoc] };
    route({
      'GET /api/xelto/workflows': { library, revision: 1 },
      'GET /api/xelto/workflows/w1/hook': { active: false, created_at: null },
      'POST /api/xelto/workflows/w1/hook': { token: 't', url: '/api/xelto/hooks/secret-token' },
    });
    mock.apiFetch.mockResolvedValue(new Response(null, { status: 204 }));
    render(<Editor document={textDoc} />, { wrapper: wrapper(USER) });
    await settle();
    fireEvent.click(screen.getByText('workflow_server.button'));
    await settle();
    fireEvent.click(screen.getByText('workflow_server.hook_create'));
    await settle();
    expect(screen.getByText('workflow_server.hook_once')).toBeTruthy();
    expect(screen.getAllByText(/\/api\/xelto\/hooks\/secret-token/).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByText('workflow_server.hook_revoke'));
    await settle();
    expect(mock.apiFetch).toHaveBeenCalledWith('/api/xelto/workflows/w1/hook', { method: 'DELETE' });
    expect(screen.queryByText('workflow_server.hook_once')).toBeNull();
    expect(screen.getByText('workflow_server.hook_create')).toBeTruthy();
  });
});

describe('curlExample', () => {
  it('sends text as JSON and audio as a file', () => {
    expect(curlExample('https://x/h', false)).toContain(`-d '{"text": "Hello"}' https://x/h`);
    expect(curlExample('https://x/h', true)).toBe('curl -X POST -F "audio=@clip.wav" https://x/h');
  });
});
