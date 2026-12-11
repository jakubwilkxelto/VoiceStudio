// XELTO fork: take a voice saved in Design straight to Clone (fork plan E5).
//
// Clone is where any text is read aloud; Design only creates the voice. After
// saving, the toast offers "Use in Clone", which selects the new profile there.
// Upstream's Clone page accepted only clone profiles with a reference clip;
// the backend already renders design profiles (sample + instruct, or instruct
// alone), so `xeltoCloneUsable` lets Clone treat them as a chosen voice.
import { useNavigate } from '@tanstack/react-router';
import type { Profile } from '@/lib/api/types';
import { selectCloneProfile } from '@/lib/store/reference';
import { runRendererTask } from '@/lib/global-error-recovery';
import { useXt } from './i18n';

type ProfileLike = Pick<Profile, 'id' | 'kind' | 'ref_audio_path' | 'ref_text' | 'instruct' | 'language'>;

/** Whether Clone can speak with this saved profile. */
export function xeltoCloneUsable(profile: Pick<Profile, 'kind' | 'ref_audio_path'>): boolean {
  return (profile.kind === 'clone' && Boolean(profile.ref_audio_path)) || profile.kind === 'design';
}

/** Toast options with a "Use in Clone" action for a freshly saved design voice. */
export function useXeltoUseInClone() {
  const navigate = useNavigate();
  const xt = useXt();
  return (profile: ProfileLike) => ({
    action: {
      label: xt('design.use_in_clone'),
      onClick: () => {
        selectCloneProfile(profile);
        runRendererTask('Open Clone with a designed voice', () => navigate({ to: '/clone' }));
      },
    },
  });
}
