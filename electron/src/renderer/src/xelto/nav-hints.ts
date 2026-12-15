import './voice-design/voice-design.css'; // fork V4: nav colour for /voice-design
// XELTO fork: one sentence on what Clone and Design are for (fork plan E5).
// Users looked for "read this text aloud" and did not know it lives in Clone,
// while Design only creates a new voice from traits. Fork plan V1 renames Clone
// to "Text to Speech" (route stays /clone).
import { useTranslation } from 'react-i18next';
import { useXt } from './i18n';

const HINTS: Record<string, string> = {
  '/clone': 'nav.clone_hint',
  '/design': 'nav.design_hint',
  '/voice-design': 'nav.design_hint', // fork V4
};

const LABELS: Record<string, string> = {
  '/clone': 'nav.clone_label',
};

function useFork(table: Record<string, string>, to: string): string | undefined {
  const xt = useXt();
  const key = table[to];
  if (!key) return undefined;
  const text = xt(key);
  // A catalog without the key (or a test without the fork bundle) keeps upstream's text.
  return text && text !== key ? text : undefined;
}

/** The hint for a navigation route, or `undefined` for routes without one. */
export function useXeltoNavHint(to: string): string | undefined {
  return useFork(HINTS, to);
}

/** The fork's name for a navigation route, or `undefined` to keep upstream's. */
export function useXeltoNavLabel(to: string): string | undefined {
  return useFork(LABELS, to);
}

/**
 * Upstream `t` for a navigation entry, with the fork's name for its route.
 * Lets `NavigationLink` keep its `t(label)` calls unchanged.
 */
export function useXeltoNavT(to: string): (key: string) => string {
  const { t } = useTranslation();
  const label = useXeltoNavLabel(to);
  return (key: string) => (label && key.startsWith('nav.') ? label : t(key));
}
