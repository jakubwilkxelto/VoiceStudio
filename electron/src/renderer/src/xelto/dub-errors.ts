// XELTO fork: localized text for dubbing errors the fork adds (fork plan A2).
import i18next from 'i18next';
import { XELTO_NS } from './i18n';

function xt(key: string, options?: Record<string, unknown>): string {
  const value: unknown = i18next.t(key, { ns: XELTO_NS, ...options });
  return typeof value === 'string' && value ? value : key;
}

function languageName(code: string): string {
  try {
    const names = new Intl.DisplayNames([i18next.language || 'en'], { type: 'language' });
    return names.of(code) || code;
  } catch {
    return code;
  }
}

/** Text for a fork error detail, or `undefined` when the detail is not one of ours. */
export function xeltoDubErrorMessage(detail: unknown): string | undefined {
  if (!detail || typeof detail !== 'object') return undefined;
  const { code, detected, target } = detail as Record<string, unknown>;
  if (code !== 'dub_source_language_mismatch') return undefined;
  if (typeof detected !== 'string' || typeof target !== 'string') return undefined;
  return xt('dub.source_mismatch', {
    detected: languageName(detected),
    target: languageName(target),
  });
}
