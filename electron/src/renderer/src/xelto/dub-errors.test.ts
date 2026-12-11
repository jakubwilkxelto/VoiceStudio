import i18next from 'i18next';
import { beforeAll, describe, expect, it } from 'vitest';
import { XELTO_LOCALES, XELTO_NS } from './i18n';
import { xeltoDubErrorMessage } from './dub-errors';

beforeAll(async () => {
  if (!i18next.isInitialized) await i18next.init({ lng: 'en', resources: {} });
  await i18next.changeLanguage('en');
  i18next.addResourceBundle('en', XELTO_NS, XELTO_LOCALES.en, true, true);
});

describe('xeltoDubErrorMessage', () => {
  it('names both languages for a source/target mismatch', () => {
    const text = xeltoDubErrorMessage({
      code: 'dub_source_language_mismatch',
      detected: 'pl',
      target: 'en',
    });
    expect(text).toContain('Polish');
    expect(text).toContain('English');
  });

  it('ignores other errors', () => {
    expect(xeltoDubErrorMessage({ code: 'dub_untranslated' })).toBeUndefined();
    expect(xeltoDubErrorMessage('plain')).toBeUndefined();
    expect(xeltoDubErrorMessage(null)).toBeUndefined();
  });
});
