// XELTO fork V2/V3: what a saved voice works with, on its library card. A voice
// with a recorded sample (a clone, a locked take, a rendered design) conditions
// any cloning engine; a design recipe without a sample only its own engine.
import type { Profile } from '@/lib/api/types';
import { useXt } from './i18n';
import { useXeltoVariantIndex } from './voice-languages';

/** Languages with their own reference clip (fork V3), added to `GET /profiles` rows. */
export type ProfileWithVariants = Profile & { variant_languages?: string[] };

export function xeltoVoiceIsPortable(profile: Profile): boolean {
  return Boolean(profile.locked_audio_path || profile.ref_audio_path);
}

/** The engine a design recipe was authored on (`omnivoice` for older rows). */
export function xeltoRecipeEngine(profile: Profile): string {
  try {
    const engine = JSON.parse(profile.design_recipe || '{}')?.engine;
    return typeof engine === 'string' && engine ? engine : 'omnivoice';
  } catch {
    return 'omnivoice';
  }
}

export function XeltoVoiceReach({ profile }: { profile: ProfileWithVariants }) {
  const xt = useXt();
  const reach = xeltoVoiceIsPortable(profile)
    ? xt('voice_reach.any_cloning')
    : xt('voice_reach.engine_only', { engine: xeltoRecipeEngine(profile) });
  const index = useXeltoVariantIndex();
  const languages = profile.variant_languages ?? index.data?.[profile.id] ?? [];
  return (
    <p className="mt-0.5 flex min-w-0 flex-wrap items-center gap-1 text-[11px] text-muted-foreground">
      <span className="truncate">{reach}</span>
      {languages.map((language) => (
        <span
          key={language}
          className="rounded bg-muted px-1 font-medium uppercase"
          title={xt('voice_reach.variant', { language })}
        >
          {language}
        </span>
      ))}
    </p>
  );
}
