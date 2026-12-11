// XELTO fork: a sidebar the user expands by hand stays expanded (fork plan H1).
//
// Upstream remembered a manual expansion only for one page at one window width
// (`expandedLibraryContext = path:narrow`) and never read it back after a
// refresh, so the sidebar folded again on every navigation. Here the manual
// choice becomes the same global preference as Settings → Appearance → Keep the
// sidebar expanded; only a window too narrow for both panes still uses the rail.
import { useSyncExternalStore } from 'react';

/** Below this width the sidebar would cover the page, so it always folds. */
export const NARROW_QUERY = '(max-width: 899px)';

export function useXeltoNarrowViewport(): boolean {
  return useSyncExternalStore(
    (notify) => {
      const query = window.matchMedia(NARROW_QUERY);
      query.addEventListener('change', notify);
      return () => query.removeEventListener('change', notify);
    },
    () => window.matchMedia(NARROW_QUERY).matches,
    () => false,
  );
}

/** Workspace patch for a manual expand/collapse at `context` (`path:compact`). */
export function xeltoSidebarPatch(open: boolean, context: string) {
  return open
    ? { libraryOpen: true, expandedLibraryContext: context, autoCollapseSidebar: false }
    : { libraryOpen: false, expandedLibraryContext: null };
}
