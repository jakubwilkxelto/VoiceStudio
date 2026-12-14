import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const mock = vi.hoisted(() => ({ apiJson: vi.fn(), apiFetch: vi.fn(), toast: { error: vi.fn() } }));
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

import { XeltoRunHistory, duration, type HistoryRun } from './workflow-history';

const RUN: HistoryRun = {
  id: 'r1',
  workflow_id: 'w1',
  workflow_name: 'Old name',
  trigger: 'webhook',
  status: 'failed',
  error: 'workflowRun.step_failed',
  created_at: 1_700_000_000,
  updated_at: 1_700_000_004,
  items: [{
    name: 'clip',
    state: 'failed',
    error: 'normalizer exploded',
    started: 1_700_000_000,
    finished: 1_700_000_003,
    trace: [
      { step: 'b', kind: 'speak', started: 1_700_000_000, ms: 1200, state: 'done' },
      { step: 'c', kind: 'normalize', started: 1_700_000_001, ms: 40, state: 'failed' },
    ],
  }],
};

async function settle() {
  await act(async () => {
    for (let i = 0; i < 5; i += 1) await Promise.resolve();
  });
}

beforeEach(() => {
  mock.apiJson.mockReset();
  mock.apiFetch.mockReset();
});
afterEach(cleanup);

describe('run history (fork G5.3)', () => {
  it('formats durations', () => {
    expect(duration(40)).toBe('40 ms');
    expect(duration(1200)).toBe('1.2 s');
    expect(duration(125_000)).toBe('2 min 5 s');
  });

  it('lists runs and shows the chosen run step by step', async () => {
    mock.apiJson.mockResolvedValue({ runs: [RUN], next: null });
    const open = vi.fn();
    render(
      <XeltoRunHistory open onClose={() => {}} workflows={[{ id: 'w1', name: 'Dubbing' }]} onOpenWorkflow={open} />,
    );
    await settle();
    expect(mock.apiJson).toHaveBeenCalledWith('/api/xelto/runs?limit=50');
    // The workflow's current name wins over the one saved with the run.
    expect(screen.getAllByText('Dubbing').length).toBeGreaterThan(0);
    expect(screen.getByText('1. workflows.step_speak')).toBeTruthy();
    expect(screen.getByText('2. workflows.step_normalize').className).toContain('destructive');
    expect(screen.getByText('normalizer exploded')).toBeTruthy();
    fireEvent.click(screen.getByText('workflow_history.open_workflow'));
    expect(open).toHaveBeenCalledWith('w1');
  });

  it('filters by status and deletes a finished run', async () => {
    mock.apiJson.mockResolvedValue({ runs: [RUN], next: null });
    mock.apiFetch.mockResolvedValue(new Response(null, { status: 204 }));
    render(<XeltoRunHistory open onClose={() => {}} workflows={[]} onOpenWorkflow={() => {}} />);
    await settle();
    expect(screen.getAllByText('Old name').length).toBeGreaterThan(0);
    fireEvent.change(screen.getByLabelText('workflow_history.filter_status'), { target: { value: 'failed' } });
    await settle();
    expect(mock.apiJson).toHaveBeenLastCalledWith('/api/xelto/runs?limit=50&status=failed');
    fireEvent.click(screen.getByText('workflow_history.delete'));
    await settle();
    expect(mock.apiFetch).toHaveBeenCalledWith('/api/xelto/runs/r1', { method: 'DELETE' });
    expect(screen.getByText('workflow_history.empty')).toBeTruthy();
  });
});
