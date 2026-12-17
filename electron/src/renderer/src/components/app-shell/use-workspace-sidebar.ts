import { useSyncExternalStore } from 'react';
import { useRouterState } from '@tanstack/react-router';
import { setWorkspace, useWorkspace } from '@/lib/store/workspace';
import { XELTO_AUDIO_ROUTES } from '@/xelto/audio-nav'; // XELTO: fork N1
import { useXeltoNarrowViewport, xeltoSidebarPatch } from '@/xelto/sidebar-preference'; // XELTO: fork H1

const SECONDARY_ROUTES = new Set([
  '/stories',
  '/audiobook',
  '/tools',
  '/batch',
  '/gallery',
  '/personas',
  '/projects',
  '/dub',
  '/design',
  '/transcriptions',
  '/calls',
  '/workflows',
  '/settings',
  // No pane of their own, but they keep the same icon rail as every other
  // workspace so the navigation never changes shape between pages.
  '/integrations',
  '/api-activity',
  '/pro',
  ...XELTO_AUDIO_ROUTES, // XELTO: fork N1
]);
// Voice-section routes whose context pane is the shared library (ContextSidebar).
export const LIBRARY_ROUTES = new Set(['/', '/clone']);
// Rail + context panel, as in VS Code, Slack and Linear: a section that brings its
// own pane keeps navigation to an icon rail so the window never shows two wide
// sidebars. The full navigation stays one click (or the Keep-expanded
// preference) away. A genuinely narrow window always uses the rail.
// Browser zoom and Windows display scaling are included in the CSS viewport
// width, so this threshold also covers high-DPI layouts.
const COMPACT_QUERY = '(max-width: 1200px)';

function normalize(pathname: string): string {
  return pathname.replace(/\/+$/, '') || '/';
}

function routeHasSecondarySidebar(pathname: string): boolean {
  const normalized = normalize(pathname);
  return (
    LIBRARY_ROUTES.has(normalized) ||
    [...SECONDARY_ROUTES].some(
      (route) => normalized === route || normalized.startsWith(`${route}/`),
    )
  );
}

export function useCompactViewport(): boolean {
  return useSyncExternalStore(
    (notify) => {
      const query = window.matchMedia(COMPACT_QUERY);
      query.addEventListener('change', notify);
      return () => query.removeEventListener('change', notify);
    },
    () => window.matchMedia(COMPACT_QUERY).matches,
    () => false,
  );
}

export function useWorkspaceSidebarState() {
  const layout = useWorkspace();
  const pathname = useRouterState({ select: (state) => state.location.pathname });
  const compactViewport = useCompactViewport();
  const secondaryWorkspace = routeHasSecondarySidebar(pathname);
  // Where the user last asked for the full sidebar; it only applies to this exact page and window size.
  const context = `${pathname}:${compactViewport}`;
  const forceExpanded = layout.expandedLibraryContext === context;
  // Folding on its own needs the preference; closing it by hand does not.
  const narrowViewport = useXeltoNarrowViewport(); // XELTO: fork H1
  const wantsRail = (layout.autoCollapseSidebar !== false && (secondaryWorkspace || compactViewport)) || narrowViewport; // XELTO: fork H1
  const compact = !layout.libraryOpen || (wantsRail && !forceExpanded);
  const setOpen = (open: boolean) => setWorkspace(xeltoSidebarPatch(open, context)); // XELTO: fork H1
  return { compact, compactViewport, forceExpanded, secondaryWorkspace, setOpen };
}
