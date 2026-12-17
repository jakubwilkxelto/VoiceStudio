// XELTO fork N3: state of the Text to Speech side panel (tts-side-panel.tsx).
//
// On a wide window the panel is part of the screen: open until closed, and the
// choice is remembered. On a narrow one it would squeeze the text field, so it
// starts closed every time and opening it lasts for this visit.
import { useEffect, useSyncExternalStore } from 'react';

export type TtsPanelTab = 'settings' | 'history';
interface PanelState {
  open: boolean;
  narrowOpen: boolean;
  tab: TtsPanelTab;
  /** The panel is on screen now, not displaced by another pane. */
  shown: boolean;
}

const KEY = 'voicestudio.xelto.tts-panel';
/** Navigation, text field and panel side by side. */
export const WIDE_QUERY = '(min-width: 1280px)';

function read(): PanelState {
  let saved: { open?: unknown; tab?: unknown } = {};
  try {
    saved = JSON.parse(localStorage.getItem(KEY) ?? '{}') ?? {};
  } catch {
    // Defaults apply when storage is unavailable or damaged.
  }
  return {
    open: saved.open !== false,
    narrowOpen: false,
    tab: saved.tab === 'history' ? 'history' : 'settings',
    shown: false,
  };
}

let state = read();
const listeners = new Set<() => void>();

function patch(change: Partial<PanelState>) {
  state = { ...state, ...change };
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function isWide(): boolean {
  return window.matchMedia(WIDE_QUERY).matches;
}

/** Test hook: forget what this session did and read storage again. */
export function reloadXeltoTtsPanel() {
  patch(read());
}

export function setXeltoTtsPanel(open: boolean, tab: TtsPanelTab = state.tab) {
  patch(isWide() ? { open, tab } : { narrowOpen: open, tab });
  try {
    localStorage.setItem(KEY, JSON.stringify({ open: state.open, tab: state.tab }));
  } catch {
    // The panel still works for this session.
  }
}

export function useXeltoTtsPanel(): { open: boolean; tab: TtsPanelTab } {
  const current = useSyncExternalStore(subscribe, () => state);
  const wide = useSyncExternalStore(
    (notify) => {
      const query = window.matchMedia(WIDE_QUERY);
      query.addEventListener('change', notify);
      return () => query.removeEventListener('change', notify);
    },
    isWide,
    () => true,
  );
  return { open: wide ? current.open : current.narrowOpen, tab: current.tab };
}

/** For the panel itself: reports that it is on screen. */
export function useReportTtsPanelShown() {
  useEffect(() => {
    patch({ shown: true });
    return () => patch({ shown: false });
  }, []);
}

/** The composer drops its engine row and settings button while the panel shows them. */
export function useXeltoTtsPanelShown(): boolean {
  return useSyncExternalStore(subscribe, () => state.shown);
}
