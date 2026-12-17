import '@/i18n';
import i18next from 'i18next';
import { StrictMode } from 'react';
import { act, cleanup, fireEvent, render, renderHook, screen } from '@testing-library/react';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';

const navigate = vi.hoisted(() => vi.fn());
vi.mock('@tanstack/react-router', async (original) => ({ ...(await original<object>()), useNavigate: () => navigate }));
vi.mock('@/features/clone/action-bar', () => ({ ProductionSettings: () => <p>production settings</p> }));
vi.mock('@/features/clone/voices-sidebar', () => ({ RecentTakes: () => <p>recent takes</p> }));
vi.mock('./tts-engine-picker', () => ({ XeltoTtsEnginePicker: () => <p>engine picker</p> }));
vi.mock('@/hooks/use-profiles', () => ({
  useProfiles: () => ({ data: [{ id: 'v1', name: 'Anna', kind: 'clone', ref_audio_path: 'a.wav' }] }),
}));

import { cloneSettingsStore, setCloneSetting } from '@/lib/store/clone-settings';
import { XeltoHomeQuickStart } from './home-quick-start';
import { QUICK_START_WAIT_MS, requestXeltoQuickStart, useXeltoQuickStart } from './quick-start';
import { WIDE_QUERY, reloadXeltoTtsPanel, useXeltoTtsPanelShown } from './tts-panel-state';
import { XeltoTtsPanelButtons, XeltoTtsSidePanel } from './tts-side-panel';

let wide = true;
beforeAll(async () => {
  await i18next.changeLanguage('en');
});
beforeEach(() => {
  wide = true;
  localStorage.clear();
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: query === WIDE_QUERY && wide,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
  act(() => reloadXeltoTtsPanel());
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  navigate.mockReset();
});

function Composer() {
  return <output>{useXeltoTtsPanelShown() ? 'in panel' : 'in composer'}</output>;
}
function Screen({ covered = false, onOpen = () => {} }: { covered?: boolean; onOpen?: () => void }) {
  return (
    <>
      <XeltoTtsPanelButtons onOpen={onOpen} />
      <Composer />
      {!covered && <XeltoTtsSidePanel />}
    </>
  );
}

describe('N3: side panel', () => {
  it('is open on a wide window and takes the settings from the composer', () => {
    render(<Screen />);
    expect(screen.getByText('engine picker')).toBeInTheDocument();
    expect(screen.getByText('production settings')).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('in panel');
  });

  it('opens History from the header and remembers the choice', () => {
    const onOpen = vi.fn();
    render(<Screen onOpen={onOpen} />);
    fireEvent.click(screen.getByRole('button', { name: 'History' }));
    expect(screen.getByText('recent takes')).toBeInTheDocument();
    expect(onOpen).toHaveBeenCalledTimes(1); // closes a pane that would cover it
    fireEvent.click(screen.getByRole('button', { name: 'History' }));
    expect(screen.queryByText('recent takes')).toBeNull();
    expect(screen.getByRole('status')).toHaveTextContent('in composer');
    act(() => reloadXeltoTtsPanel());
    expect(screen.queryByText('recent takes')).toBeNull();
  });

  it('gives the settings back while another pane covers it', () => {
    const view = render(<Screen />);
    view.rerender(<Screen covered />);
    expect(screen.getByRole('status')).toHaveTextContent('in composer');
    view.rerender(<Screen />);
    expect(screen.getByRole('status')).toHaveTextContent('in panel');
  });

  it('starts closed on a narrow window without changing the wide choice', () => {
    wide = false;
    const view = render(<Screen />);
    expect(screen.getByRole('status')).toHaveTextContent('in composer');
    fireEvent.click(screen.getByRole('button', { name: 'Settings' }));
    expect(screen.getByText('engine picker')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Settings' }));
    view.unmount();
    wide = true;
    act(() => reloadXeltoTtsPanel());
    render(<Screen />);
    expect(screen.getByRole('status')).toHaveTextContent('in panel');
  });
});

describe('N4: quick start', () => {
  it('generates once, as soon as the page is ready', () => {
    const generate = vi.fn();
    const { rerender } = renderHook(({ ready }) => useXeltoQuickStart(ready, generate), { initialProps: { ready: false } });
    act(() => requestXeltoQuickStart());
    expect(generate).not.toHaveBeenCalled();
    rerender({ ready: true });
    rerender({ ready: false });
    rerender({ ready: true });
    expect(generate).toHaveBeenCalledTimes(1);
  });

  it('generates once when React runs effects twice', () => {
    const generate = vi.fn();
    act(() => requestXeltoQuickStart());
    renderHook(() => useXeltoQuickStart(true, generate), { wrapper: StrictMode });
    expect(generate).toHaveBeenCalledTimes(1);
  });

  it('forgets a request the page could not serve in time', () => {
    vi.useFakeTimers();
    const generate = vi.fn();
    const { rerender } = renderHook(({ ready }) => useXeltoQuickStart(ready, generate), { initialProps: { ready: false } });
    act(() => requestXeltoQuickStart());
    act(() => void vi.advanceTimersByTime(QUICK_START_WAIT_MS + 1));
    rerender({ ready: true });
    expect(generate).not.toHaveBeenCalled();
  });

  it('edits the Text to Speech draft and opens the page', () => {
    act(() => {
      setCloneSetting('text', 'My draft');
      setCloneSetting('selectedProfileId', 'v1');
    });
    render(<XeltoHomeQuickStart />);
    const field = screen.getByRole('textbox');
    expect(field).toHaveValue('My draft');
    fireEvent.change(field, { target: { value: 'My longer draft' } });
    expect(cloneSettingsStore.state.text).toBe('My longer draft');
    expect(screen.getByRole('button', { name: /Anna/ })).toBeInTheDocument();
    fireEvent.submit(field.closest('form')!);
    expect(navigate).toHaveBeenCalledWith({ to: '/clone' });
    const generate = vi.fn();
    renderHook(() => useXeltoQuickStart(true, generate));
    expect(generate).toHaveBeenCalledTimes(1);
  });

  it('does not generate without a voice', () => {
    act(() => {
      setCloneSetting('text', 'Hello');
      setCloneSetting('selectedProfileId', null);
    });
    render(<XeltoHomeQuickStart />);
    fireEvent.submit(screen.getByRole('textbox').closest('form')!);
    expect(navigate).toHaveBeenCalledWith({ to: '/clone' });
    const generate = vi.fn();
    renderHook(() => useXeltoQuickStart(true, generate));
    expect(generate).not.toHaveBeenCalled();
  });
});
