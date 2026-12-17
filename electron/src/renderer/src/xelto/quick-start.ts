// XELTO fork N4: Home → "Generate" opens Text to Speech and starts the take there,
// so the result, its player and any setup notice are where they always are.
import { useEffect, useRef, useSyncExternalStore } from 'react';

/** How long the screen may take to become ready (profiles, engine state) before the request lapses. */
export const QUICK_START_WAIT_MS = 15_000;

let request: { until: number } | null = null;
const listeners = new Set<() => void>();

function set(next: typeof request) {
  request = next;
  listeners.forEach((listener) => listener());
}

/** Ask Text to Speech to generate the current draft once it is ready. */
export function requestXeltoQuickStart() {
  set({ until: Date.now() + QUICK_START_WAIT_MS });
}

/** Hook for ClonePage: generates once when a request is waiting and nothing blocks it. */
export function useXeltoQuickStart(ready: boolean, generate: () => unknown) {
  const run = useRef(generate);
  run.current = generate;
  const waiting = useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    () => request,
  );
  useEffect(() => {
    // Compared with the live value: React may run an effect twice (StrictMode), and
    // the second run still sees the request the first one already served.
    if (!waiting || request !== waiting) return;
    const left = waiting.until - Date.now();
    if (left <= 0) {
      set(null);
      return;
    }
    if (ready) {
      set(null);
      void run.current();
      return;
    }
    // A late start would surprise someone who has moved on to editing.
    const timer = setTimeout(() => set(null), left);
    return () => clearTimeout(timer);
  }, [waiting, ready]);
}
