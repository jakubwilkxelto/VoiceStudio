// XELTO fork: one sentence on what Clone and Design are for (fork plan E5).
// Users looked for "read this text aloud" and did not know it lives in Clone,
// while Design only creates a new voice from traits.
import { useXt } from './i18n';

const HINTS: Record<string, string> = {
  '/clone': 'nav.clone_hint',
  '/design': 'nav.design_hint',
};

/** The hint for a navigation route, or `undefined` for routes without one. */
export function useXeltoNavHint(to: string): string | undefined {
  const xt = useXt();
  const key = HINTS[to];
  if (!key) return undefined;
  const hint = xt(key);
  // A catalog without the key (or a test without the fork bundle) keeps upstream's text.
  return hint && hint !== key ? hint : undefined;
}
