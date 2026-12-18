// XELTO fork K4: the Settings pages the fork adds, joined to upstream's extra
// pages in settings-page.tsx. Not in USER_SETTINGS_PAGES (admin-visibility.ts),
// so a signed-in user without the admin role does not see them.
import { BoxesIcon } from 'lucide-react';
import { XeltoEngineCatalogSettings } from './engine-catalog-page';

export const XELTO_ENGINE_CATALOG_ROUTE = '/settings/engine-catalog';

export const XELTO_SETTINGS_PAGES = [
  {
    to: XELTO_ENGINE_CATALOG_ROUTE,
    // In the default namespace (xelto/i18n.ts UPSTREAM_GROUPS: settings_pages → xeltoSettings),
    // because the settings navigation translates these labels itself.
    label: 'xeltoSettings.engine_catalog',
    Icon: BoxesIcon,
    Component: XeltoEngineCatalogSettings,
    fields: ['xeltoSettings.engine_catalog', 'xeltoSettings.engine_catalog_search'],
  },
] as const;
