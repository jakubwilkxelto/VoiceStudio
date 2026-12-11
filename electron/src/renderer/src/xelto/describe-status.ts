// XELTO fork: say which voice traits a description was mapped to (fork plan E2).
//
// Upstream's status line only hinted at words to try, so it was unclear what
// a description like "deep, elderly" actually changed. The traits come from
// the draft's `mapped` details (POST /design/describe, applied by
// `applyDescription`). Returns undefined where upstream's own text applies:
// free-form engines, a mapping in flight or failed, an empty description.
import type { TFunction } from 'i18next';
import { detailLabel } from '@/features/design/detail-labels';
import type { useXt } from './i18n';

type Xt = ReturnType<typeof useXt>;

export function xeltoDescriptionStatus({
  t,
  xt,
  description,
  mapped,
  mapper,
  freeform,
}: {
  t: TFunction;
  xt: Xt;
  description: string;
  mapped: Record<string, string>;
  mapper: { pending: boolean; matched: boolean; failed: boolean; unmatched: string[] };
  freeform: boolean;
}): string | undefined {
  if (freeform || mapper.pending || mapper.failed || !description.trim()) return undefined;
  if (!mapper.matched) return xt('design.describe_none', { details: t('clone.details') });
  const traits = Object.values(mapped)
    .filter((value) => value && value !== 'Auto')
    .map((value) => detailLabel(t, value));
  if (!traits.length) return undefined;
  const recognized = xt('design.describe_recognized', { items: traits.join(' · ') });
  if (!mapper.unmatched.length) return recognized;
  return `${recognized} ${xt('design.describe_unrecognized', { items: mapper.unmatched.join(', ') })}`;
}
