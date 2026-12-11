// XELTO fork (G1): debounced localStorage autosave for the workflow library.
//
// Upstream wrote the whole library to localStorage, synchronously, on every
// change; dragging a step changed it on every pointer move. Writes now wait for
// a quiet moment and are flushed when the page hides or the editor unmounts, so
// closing the tab loses nothing.
import { useCallback, useEffect, useRef } from 'react';

export const WRITE_DELAY_MS = 300;

export function useXeltoDebouncedStorage(
  key: string,
  value: unknown,
  onError: (error: unknown) => void,
  delayMs = WRITE_DELAY_MS,
) {
  const state = useRef({ key, value, onError, dirty: false });
  state.current.key = key;
  state.current.value = value;
  state.current.onError = onError;

  const flush = useCallback(() => {
    const current = state.current;
    if (!current.dirty) return;
    current.dirty = false;
    try {
      window.localStorage.setItem(current.key, JSON.stringify(current.value));
    } catch (error) {
      current.onError(error);
    }
  }, []);

  useEffect(() => {
    state.current.dirty = true;
    const timer = window.setTimeout(flush, delayMs);
    return () => window.clearTimeout(timer);
  }, [value, delayMs, flush]);

  useEffect(() => {
    window.addEventListener('pagehide', flush);
    return () => {
      window.removeEventListener('pagehide', flush);
      flush();
    };
  }, [flush]);

  return flush;
}
