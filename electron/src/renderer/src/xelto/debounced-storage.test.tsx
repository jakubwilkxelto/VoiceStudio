import { act, cleanup, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from 'vitest';

vi.mock('react-i18next', async (importOriginal) => ({
  ...(await importOriginal<typeof import('react-i18next')>()),
  useTranslation: () => ({ t: (key: string, options?: { defaultValue?: string }) => options?.defaultValue ?? key }),
}));

import { useWorkflowLibrary } from '@/features/workflows/use-workflow-library';
import { WORKFLOW_STORAGE_KEY } from '@/features/workflows/workflow-model';
import { useXeltoDebouncedStorage, WRITE_DELAY_MS } from './debounced-storage';

let setItem: MockInstance<Storage['setItem']>;

beforeEach(() => {
  vi.useFakeTimers();
  window.localStorage.clear();
  setItem = vi.spyOn(Storage.prototype, 'setItem');
});

afterEach(() => {
  cleanup();
  setItem.mockRestore();
  vi.useRealTimers();
});

function writesOf(key: string) {
  return setItem.mock.calls.filter(([written]) => written === key);
}

describe('useXeltoDebouncedStorage', () => {
  it('writes once after a burst of changes, with the last value', () => {
    const { rerender } = renderHook(({ value }) => useXeltoDebouncedStorage('k', value, vi.fn()), {
      initialProps: { value: 0 },
    });
    for (let value = 1; value <= 20; value += 1) rerender({ value });
    expect(writesOf('k')).toHaveLength(0);
    act(() => vi.advanceTimersByTime(WRITE_DELAY_MS));
    expect(writesOf('k')).toEqual([['k', '20']]);
  });

  it('flushes a pending write on pagehide and on unmount', () => {
    const { rerender, unmount } = renderHook(
      ({ value }) => useXeltoDebouncedStorage('k', value, vi.fn()),
      { initialProps: { value: 'a' } },
    );
    act(() => window.dispatchEvent(new Event('pagehide')));
    expect(writesOf('k')).toEqual([['k', '"a"']]);

    rerender({ value: 'b' });
    unmount();
    expect(writesOf('k')).toEqual([['k', '"a"'], ['k', '"b"']]);
    act(() => vi.advanceTimersByTime(WRITE_DELAY_MS));
    expect(writesOf('k')).toHaveLength(2); // nothing left to write
  });

  it('reports a failed write', () => {
    setItem.mockImplementation(() => {
      throw new Error('quota');
    });
    const onError = vi.fn();
    renderHook(() => useXeltoDebouncedStorage('k', 1, onError));
    act(() => vi.advanceTimersByTime(WRITE_DELAY_MS));
    expect(onError).toHaveBeenCalledWith(expect.objectContaining({ message: 'quota' }));
  });
});

describe('workflow library autosave (fork G1)', () => {
  it('moving a step many times writes the library once', () => {
    const { result } = renderHook(() => useWorkflowLibrary());
    act(() => vi.advanceTimersByTime(WRITE_DELAY_MS));
    setItem.mockClear();

    act(() => {
      for (let x = 0; x < 20; x += 1)
        result.current.setLibrary((current) => ({
          ...current,
          documents: current.documents.map((document) => ({
            ...document,
            steps: document.steps.map((step, index) =>
              index === 0 ? { ...step, position: { x, y: 0 } } : step,
            ),
          })),
        }));
    });
    expect(writesOf(WORKFLOW_STORAGE_KEY)).toHaveLength(0);
    act(() => vi.advanceTimersByTime(WRITE_DELAY_MS));
    const writes = writesOf(WORKFLOW_STORAGE_KEY);
    expect(writes).toHaveLength(1);
    const saved = JSON.parse(writes[0][1] as string);
    expect(saved.documents[0].steps[0].position).toEqual({ x: 19, y: 0 });
  });
});
