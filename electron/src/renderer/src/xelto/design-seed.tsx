// XELTO fork: every Design take is a new variant unless the seed is kept (fork plan E1).
//
// Upstream's seed belongs to the draft and never changes between takes, so
// "another take" rendered the same voice again. Here a take whose seed was
// already used gets a fresh one, picked when the take starts: the draft keeps
// showing the seed of the take just heard, so saving the voice keeps that
// voice. A draft linked to a saved voice keeps its seed (it is the voice's
// identity), and so does a user who turns on "Keep seed".
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { InfoIcon } from 'lucide-react';
import { Switch } from '@/components/ui/switch';
import { estimateSpeechSeconds } from '@/features/dub/dub-review';
import { pickDesignSeed } from '@shared/utils/seed';
import { useXt } from './i18n';
import { useXeltoNavLabel } from './nav-hints';

const KEEP_KEY = 'xelto_design_keep_seed';
/** Above this many seconds of speech Voice Design tends to drift (seen with OmniVoice). */
export const LONG_DESIGN_SECONDS = 10;

export function nextDesignSeed({
  seed,
  keep,
  linked,
  lastSent,
  rng,
}: {
  seed: number;
  keep: boolean;
  linked: boolean;
  lastSent: number | null | undefined;
  rng?: () => number;
}): number {
  if (keep || linked || lastSent == null || seed !== lastSent) return seed;
  return pickDesignSeed(false, null, rng);
}

function readKeep(): boolean {
  try {
    return localStorage.getItem(KEEP_KEY) === '1';
  } catch {
    return false;
  }
}

/**
 * `seedForTake` returns the seed the next take sends; the caller stores it in
 * the draft when it differs. `latestTakeSeed` (from history) covers a reload.
 */
export function useXeltoDesignSeed(latestTakeSeed: number | null | undefined) {
  const [keep, setKeepState] = useState(readKeep);
  const lastSent = useRef<number | null>(null);
  const setKeep = (value: boolean) => {
    setKeepState(value);
    try {
      localStorage.setItem(KEEP_KEY, value ? '1' : '0');
    } catch {
      /* The choice lasts for this page only. */
    }
  };
  const seedForTake = (seed: number, linked: boolean): number => {
    const next = nextDesignSeed({
      seed,
      keep,
      linked,
      lastSent: lastSent.current ?? latestTakeSeed,
    });
    lastSent.current = next;
    return next;
  };
  return { keep, setKeep, seedForTake };
}

export function XeltoKeepSeed({
  keep,
  onChange,
  disabled,
}: {
  keep: boolean;
  onChange: (value: boolean) => void;
  disabled?: boolean;
}) {
  const xt = useXt();
  return (
    <label
      className="flex shrink-0 items-center gap-1.5 text-xs text-muted-foreground"
      title={xt('design.keep_seed_hint')}
    >
      <Switch size="sm" checked={keep} disabled={disabled} onCheckedChange={onChange} />
      {xt('design.keep_seed')}
    </label>
  );
}

export function isLongDesignText(text: string): boolean {
  return estimateSpeechSeconds(text, undefined, []) > LONG_DESIGN_SECONDS;
}

export function XeltoLongTextHint({ text }: { text: string }) {
  const { t } = useTranslation();
  const xt = useXt();
  const cloneLabel = useXeltoNavLabel('/clone');
  if (!isLongDesignText(text)) return null;
  return (
    <p role="note" className="flex items-start gap-1.5 px-1 text-xs text-muted-foreground">
      <InfoIcon aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
      <span>{xt('design.long_text_hint', { clone: cloneLabel ?? t('nav.clone') })}</span>
    </p>
  );
}
