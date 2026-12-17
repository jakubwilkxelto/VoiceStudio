import '@/i18n';
import i18next from 'i18next';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, renderHook, screen } from '@testing-library/react';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import type { Profile } from '@/lib/api/types';
import { XELTO_LOCALES, XELTO_NS } from './i18n';

const mocks = vi.hoisted(() => ({ navigate: vi.fn() }));
vi.mock('@tanstack/react-router', () => ({ useNavigate: () => mocks.navigate }));
vi.mock('@/hooks/use-profiles', () => ({ useProfiles: () => ({ data: [] }) }));
vi.mock('@/features/clone/voices-sidebar', () => ({
  SavedVoices: ({ library }: { library?: boolean }) => <div>{library ? 'voice library' : 'list'}</div>,
}));
vi.mock('@/features/clone/edit-profile', () => ({ EditProfile: () => null }));
vi.mock('@/lib/global-error-recovery', () => ({ runRendererTask: (_: string, run: () => void) => run() }));

import { XeltoMyVoices, xeltoGalleryZones, xeltoInitialZone } from './my-voices';
import { XeltoNewVoiceMenu } from './new-voice-menu';
import { takeXeltoAddVoiceRequest, useXeltoAddVoiceRequest } from './add-voice-request';
import { XeltoVoiceReach, xeltoRecipeEngine, xeltoVoiceIsPortable } from './voice-reach';

beforeAll(async () => {
  await i18next.changeLanguage('en');
  i18next.addResourceBundle('en', XELTO_NS, XELTO_LOCALES.en, true, true);
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  window.location.hash = '';
  takeXeltoAddVoiceRequest();
});

const profile = (extra: Partial<Profile>): Profile => ({
  id: 'p1',
  name: 'Anna',
  kind: 'clone',
  ref_audio_path: null,
  ref_text: null,
  instruct: null,
  language: null,
  seed: null,
  personality: null,
  vd_states: null,
  created_at: 0,
  is_locked: 0,
  ...extra,
});

describe('V2: My voices zone', () => {
  it('comes first and is where Gallery opens', () => {
    expect(xeltoGalleryZones(['archetypes', 'community', 'imports'])).toEqual([
      'mine',
      'archetypes',
      'community',
      'imports',
    ]);
    expect(xeltoInitialZone()).toBe('mine');
    window.location.hash = '#/gallery?zone=imports';
    expect(xeltoInitialZone()).toBe('imports');
    window.location.hash = '#/gallery?zone=bogus';
    expect(xeltoInitialZone()).toBe('mine');
  });

  it('labels the zone in the upstream gallery namespace', () => {
    expect(i18next.t('gallery.zone_mine')).toBe('My voices');
  });

  it('shows the editable voice library', () => {
    render(<XeltoMyVoices />);
    expect(screen.getByText('voice library')).toBeInTheDocument();
    expect(screen.getByText(/edit, rename or delete/)).toBeInTheDocument();
  });
});

describe('V2: New voice menu', () => {
  const open = () => {
    const onImport = vi.fn();
    render(<XeltoNewVoiceMenu onImport={onImport} />);
    fireEvent.click(screen.getByRole('button', { name: /New voice/ }));
    return onImport;
  };

  it('designs a voice on the new Design page', () => {
    open();
    fireEvent.click(screen.getByRole('button', { name: /Design from a description/ }));
    expect(mocks.navigate).toHaveBeenCalledWith({ to: '/voice-design' });
  });

  it('opens Text to Speech with its voice chooser for cloning', () => {
    open();
    fireEvent.click(screen.getByRole('button', { name: /Clone from a recording/ }));
    expect(mocks.navigate).toHaveBeenCalledWith({ to: '/clone' });
    const show = vi.fn();
    renderHook(() => useXeltoAddVoiceRequest(show));
    expect(show).toHaveBeenCalledOnce();
    // One-shot: the next visit does not reopen it.
    const again = vi.fn();
    renderHook(() => useXeltoAddVoiceRequest(again));
    expect(again).not.toHaveBeenCalled();
  });

  it('switches to Imports', () => {
    const onImport = open();
    fireEvent.click(screen.getByRole('button', { name: /Import a clip/ }));
    expect(onImport).toHaveBeenCalledOnce();
  });
});

describe('V2: what a voice works with', () => {
  it('a recorded sample conditions any cloning engine, a bare recipe only its own', () => {
    expect(xeltoVoiceIsPortable(profile({ ref_audio_path: 'p1.wav' }))).toBe(true);
    expect(xeltoVoiceIsPortable(profile({ kind: 'design', locked_audio_path: 'p1_locked.wav' }))).toBe(true);
    expect(xeltoVoiceIsPortable(profile({ kind: 'design' }))).toBe(false);
    expect(xeltoRecipeEngine(profile({ design_recipe: '{"engine":"voxcpm2"}' }))).toBe('voxcpm2');
    expect(xeltoRecipeEngine(profile({ design_recipe: 'not json' }))).toBe('omnivoice');
  });

  it('lists languages with their own recording, from the variant index', () => {
    const client = new QueryClient();
    client.setQueryData(['xelto', 'profile-variants'], { p1: ['cs', 'en'] });
    render(
      <QueryClientProvider client={client}>
        <XeltoVoiceReach profile={profile({ ref_audio_path: 'p1.wav' })} />
      </QueryClientProvider>,
    );
    expect(screen.getByText('Works with any cloning engine')).toBeInTheDocument();
    expect(screen.getByText('cs')).toHaveAttribute('title', 'Own recording for cs');
    expect(screen.getByText('en')).toBeInTheDocument();
  });
});
