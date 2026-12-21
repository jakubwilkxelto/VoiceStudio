// XELTO fork: strings for multi-user mode, in their own i18next namespace so the
// upstream catalog (i18n/locales) and its parity checks stay untouched.
import i18next from 'i18next';
import { useTranslation } from 'react-i18next';

export const XELTO_NS = 'xelto';

const catalogs = import.meta.glob<{ default: Record<string, unknown> }>('../i18n/xelto/*.json', {
  eager: true,
});

export const XELTO_LOCALES: Record<string, Record<string, unknown>> = Object.fromEntries(
  Object.entries(catalogs).map(([path, module]) => [
    path.replace(/^.*\/([^/]+)\.json$/, '$1'),
    module.default,
  ]),
);

/**
 * Fork groups that fill keys upstream code looks up itself in its own
 * namespace (dynamic keys such as `workflowRun.invalid_${issue}`). Merged
 * without overwriting, so upstream text always wins.
 */
export const UPSTREAM_GROUPS: Record<string, string> = {
  workflow_run: 'workflowRun',
  workflow_steps: 'workflows', // fork G2.2: workflows.step_http
  settings_skills: 'settings', // fork G2.3: settings.llmskills_workflow_agent_*
  gallery_zones: 'gallery', // fork V2: gallery.zone_mine
  upstream_nav_new: 'nav', // fork N1: nav.audio, nav.voice_changer…
  settings_pages: 'xeltoSettings', // fork K4: labels of the fork's Settings pages
};

/**
 * Fork groups that replace upstream's own text, where a name is used in too many
 * places for a hook in each (fork N1: Stories is "Script" inside "Studio").
 */
export const UPSTREAM_OVERRIDES: Record<string, string> = {
  upstream_nav: 'nav',
  upstream_home: 'homeUi',
};

/**
 * Upstream's loader skips a locale that already has a `translation` bundle, so
 * the fork's keys may only join a bundle that is already there.
 */
function fillUpstreamGroups(locale: string) {
  const catalog = XELTO_LOCALES[locale];
  if (!catalog || !i18next.hasResourceBundle(locale, 'translation')) return;
  const upstream = Object.fromEntries(
    Object.entries(UPSTREAM_GROUPS)
      .filter(([group]) => catalog[group])
      .map(([group, target]) => [target, catalog[group]]),
  );
  i18next.addResourceBundle(locale, 'translation', upstream, true, false);
  const replaced = Object.fromEntries(
    Object.entries(UPSTREAM_OVERRIDES)
      .filter(([group]) => catalog[group])
      .map(([group, target]) => [target, catalog[group]]),
  );
  i18next.addResourceBundle(locale, 'translation', replaced, true, true);
}

let filling = false;

function register() {
  for (const [locale, catalog] of Object.entries(XELTO_LOCALES)) {
    i18next.addResourceBundle(locale, XELTO_NS, catalog, true, true);
    fillUpstreamGroups(locale);
  }
  i18next.store.on('added', (locale: string, namespace: string) => {
    if (namespace !== 'translation' || filling) return;
    filling = true; // filling emits 'added' as well
    try {
      fillUpstreamGroups(locale);
    } finally {
      filling = false;
    }
  });
}

// init() rebuilds the resource store, so bundles added before it would be lost.
if (i18next.isInitialized) register();
else i18next.on('initialized', register);

/**
 * Translate a fork string. Named `xt` rather than `t` on purpose: Electron's
 * locale:check resolves every `t('…')` key against the upstream catalog.
 */
export function useXt() {
  const { t } = useTranslation(XELTO_NS);
  return t;
}
