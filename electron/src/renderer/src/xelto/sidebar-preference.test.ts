import { describe, expect, it, vi } from 'vitest';
import { xeltoSidebarPatch } from './sidebar-preference';

describe('xeltoSidebarPatch', () => {
  it('turns a manual expand into the global keep-expanded preference', () => {
    expect(xeltoSidebarPatch(true, '/clone:false')).toEqual({
      libraryOpen: true,
      expandedLibraryContext: '/clone:false',
      autoCollapseSidebar: false,
    });
  });

  it('keeps a manual collapse closed', () => {
    expect(xeltoSidebarPatch(false, '/clone:false')).toEqual({
      libraryOpen: false,
      expandedLibraryContext: null,
    });
  });
});

describe('workspace layout after a refresh', () => {
  it('restores the expanded state and the stored context', async () => {
    localStorage.setItem(
      'voicestudio.workspace-layout',
      JSON.stringify({ libraryOpen: true, autoCollapseSidebar: false, expandedLibraryContext: '/clone:false' }),
    );
    vi.resetModules();
    const { useWorkspace } = await import('@/lib/store/workspace');
    const { renderHook } = await import('@testing-library/react');
    const layout = renderHook(() => useWorkspace()).result.current;
    expect(layout).toMatchObject({
      libraryOpen: true,
      autoCollapseSidebar: false,
      expandedLibraryContext: '/clone:false',
    });
    localStorage.removeItem('voicestudio.workspace-layout');
  });
});
