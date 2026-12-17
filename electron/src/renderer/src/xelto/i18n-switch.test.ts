import { expect, it } from 'vitest';

// The fork adds keys to the upstream namespace. Upstream's loader skips a
// locale that already has a bundle there, so adding them too early would leave
// every language except the first one in English until a reload.
it('loads the upstream catalog when the language changes, with the fork keys in it', async () => {
  localStorage.setItem('voicestudio.locale', 'en');
  const { default: i18n, setAppLanguage } = await import('@/i18n');
  await import('./i18n');
  const english = i18n.t('gallery.zone_community');

  for (const [locale, mine, community] of [
    ['pl', 'Moje głosy', 'Społeczność'],
    ['de', 'Meine Stimmen', 'Community'],
  ] as const) {
    await setAppLanguage(locale);
    expect(i18n.hasResourceBundle(locale, 'translation')).toBe(true);
    expect(i18n.getResource(locale, 'translation', 'gallery.zone_community'), locale).toBe(community);
    expect(i18n.t('gallery.zone_mine'), locale).toBe(mine);
  }

  await setAppLanguage('en');
  expect(i18n.t('gallery.zone_community')).toBe(english);
  expect(i18n.t('gallery.zone_mine')).toBe('My voices');
});

it('shows fork strings in English where the fork has no catalog', async () => {
  const { default: i18n, setAppLanguage } = await import('@/i18n');
  const { XELTO_NS } = await import('./i18n');
  await setAppLanguage('bg');
  expect(i18n.getResource('bg', 'translation', 'gallery.zone_community')).toBeTruthy();
  expect(i18n.t('gallery.zone_mine')).toBe('My voices');
  expect(i18n.t('menu.sign_out', { ns: XELTO_NS })).toBe('Sign out');
});
