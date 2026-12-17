// XELTO fork N1: the "Audio" group (Voice Changer, Voice Isolator, Sound Effects)
// and the Studio name, closer to how ElevenLabs arranges its menu.
//
// Upstream keeps Convert and Sound effects as panes of Tools, without an address
// of their own. The pages live in audio-pages.tsx; this module stays light, as
// the navigation and the command palette load it at startup.
import './audio-nav.css';
import { useNavigate } from '@tanstack/react-router';
import { useTranslation } from 'react-i18next';
import { EarIcon, HeadphonesIcon, SparklesIcon, Wand2Icon } from 'lucide-react';
import type { CommandItem } from '@/components/command-palette-items';
import { useXt } from './i18n';
import { useXeltoUser } from './session';

export type XeltoAudioRoute = '/voice-changer' | '/voice-isolator' | '/sound-effects';

export const XeltoAudioGroupIcon = HeadphonesIcon;
export const XELTO_AUDIO_DESTINATIONS = [
  ['/voice-changer', 'nav.voice_changer', Wand2Icon],
  ['/voice-isolator', 'nav.voice_isolator', EarIcon],
  ['/sound-effects', 'sfx.title', SparklesIcon],
] as const satisfies readonly (readonly [XeltoAudioRoute, string, typeof Wand2Icon])[];
export const XELTO_AUDIO_ROUTES = XELTO_AUDIO_DESTINATIONS.map(([to]) => to);

/** Convert and Sound effects moved out of Tools. A variable, so upstream's panes stay compiled. */
export const XELTO_AUDIO_PAGES: boolean = true;

/** `t` for menu groups: the Stories group is "Studio", its first entry keeps its own name. */
export function useXeltoGroupT(): (key: string) => string {
  const { t } = useTranslation();
  const xt = useXt();
  return (key) => {
    if (key !== 'nav.stories') return t(key);
    const studio = xt('upstream_nav_new.studio');
    // Tests without the fork catalog get the key back: keep upstream's name there.
    return studio && studio !== 'upstream_nav_new.studio' ? studio : t(key);
  };
}

/** Probe reads a path on the server's disk: always refused in multi-user mode. */
export function useXeltoToolVisible(): (id: string) => boolean {
  const multiuser = useXeltoUser() !== null;
  return (id) => !(multiuser && id === 'probe');
}

const KEYWORDS: Record<XeltoAudioRoute, string[]> = {
  '/voice-changer': ['voice changer', 'convert', 'speech to speech'],
  '/voice-isolator': ['voice isolator', 'clean', 'noise', 'vocals'],
  '/sound-effects': ['sound effects', 'sfx'],
};

export function useXeltoAudioCommands(group: string): CommandItem[] {
  const { t } = useTranslation();
  const navigate = useNavigate();
  return XELTO_AUDIO_DESTINATIONS.map(([to, label, icon]) => ({
    id: to.slice(1),
    label: t(label),
    keywords: KEYWORDS[to],
    group,
    icon,
    run: () => navigate({ to }),
  }));
}
