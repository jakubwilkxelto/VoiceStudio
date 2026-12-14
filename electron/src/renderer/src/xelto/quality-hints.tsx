// XELTO fork: what each translation quality does and costs (fork plan C4).
//
// Upstream labels the Fast / Autofit / Cinematic tiles with one word and a shared
// tooltip, so it is not clear which one adds LLM calls or fits lines to their
// slot. The overflow rescue switch also looks active under timing strategies
// that never use it.
import { InfoIcon } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import type { TranslationEngine } from '@/features/settings/translation-settings';
import type { DubSession } from '@/features/dub/dub-session';
import { useXt } from './i18n';

type Quality = 'fast' | 'autofit' | 'cinematic';

/**
 * The fork catalog key describing a quality. With the LLM translator the
 * review-and-adapt pass is skipped (it already phrases naturally), so only
 * the fit pass is left (backend `_maybe_cinematic`, `already_llm`).
 */
export function xeltoQualityHintKey(quality: string, provider?: Pick<TranslationEngine, 'id'>) {
  if (quality === 'fast') return 'dub.quality_fast_hint';
  if (quality !== 'autofit' && quality !== 'cinematic') return null;
  return `dub.quality_${quality as Quality}${provider?.id === 'openai' ? '_llm' : ''}_hint`;
}

/** One line under the quality tiles describing the selected one. */
export function XeltoQualityHint({
  quality,
  provider,
}: {
  quality: string;
  provider?: Pick<TranslationEngine, 'id'>;
}) {
  const xt = useXt();
  const key = xeltoQualityHintKey(quality, provider);
  if (!key) return null;
  return (
    <p data-slot="xelto-quality-hint" className="px-1 text-[11px] leading-snug text-muted-foreground">
      {xt(key)}
    </p>
  );
}

/**
 * Overflow rescue only changes Concise and Smart fit renders; SRT-only projects
 * switch to fixed windows with it under any strategy (backend
 * `uses_fixed_windows`, `dub_generate.py`).
 */
export function xeltoAutoFitInert(session: Pick<DubSession, 'timingStrategy' | 'subtitleOnly'>) {
  if (session.subtitleOnly) return false;
  const strategy = session.timingStrategy || 'strict_slot';
  return strategy === 'strict_slot' || strategy === 'stretch_video';
}

export function XeltoAutoFitHint({
  session,
}: {
  session: Pick<DubSession, 'timingStrategy' | 'subtitleOnly' | 'autoFitOverflow'>;
}) {
  const { t } = useTranslation();
  const xt = useXt();
  if (!xeltoAutoFitInert(session)) return null;
  return (
    <p role="status" className="flex items-start gap-1.5 text-[11px] leading-snug text-muted-foreground">
      <InfoIcon aria-hidden="true" className="mt-px size-3.5 shrink-0" />
      <span>
        {xt('dub.auto_fit_inert', {
          concise: t('dub.timing_concise'),
          smart: t('dub.timing_smart_fit'),
        })}
      </span>
    </p>
  );
}
