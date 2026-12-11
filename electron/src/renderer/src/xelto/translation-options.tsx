// XELTO fork: LLM translation options in the panel, with what they cost (fork plan C3).
//
// Upstream keeps Auto glossary, Reflect pass and Suggest shorter lines as chips
// inside the translator drop-up, so they are easy to miss and nothing says how
// many LLM calls a translation will make. Here they sit in the translation
// panel (bound to the same session fields as the chips) with an estimate.
import { useId } from 'react';
import { useTranslation } from 'react-i18next';
import { BookAIcon, ScanEyeIcon, ScissorsIcon, type LucideIcon } from 'lucide-react';
import { Switch } from '@/components/ui/switch';
import type { TranslationEngine } from '@/features/settings/translation-settings';
import { DubInfoTip } from '@/features/dub/dub-info-tip';
import { setDubTranslationOptions, type DubSession } from '@/features/dub/dub-session';
import { translationToggleRows, type ToggleRow } from '@/features/dub/dub-translation-toggles';
import { translationTargetCode } from '@/lib/translation-targets';
import { useXt } from './i18n';

const ICON: Record<ToggleRow['key'], LucideIcon> = {
  autoGlossary: BookAIcon,
  reflectPass: ScanEyeIcon,
  condenseSuggest: ScissorsIcon,
};

/** Extra calls per line in the backend passes (`dub_translate.py`, `translator.py`). */
const REFINE_CALLS = 2; // reflect, or cinematic REFLECT + ADAPT
const FIT_ATTEMPTS = 3; // speech_rate.MAX_ATTEMPTS, only for lines off their slot
const CONDENSE_ATTEMPTS = 2; // dub_translate._CONDENSE_ATTEMPTS, only for "impossible" lines

export interface LlmCallInput {
  lines: number;
  targets?: number;
  provider?: Pick<TranslationEngine, 'id'>;
  quality: string;
  autoGlossary?: boolean;
  reflect?: boolean;
  condense?: boolean;
}

/**
 * LLM calls a translation makes: `base` always happen, `max` adds the passes
 * that only run for lines that miss their slot (fitting) or cannot be spoken in
 * time (condense). Per-line calls run once per target language.
 */
export function estimateLlmCalls({
  lines,
  targets = 1,
  provider,
  quality,
  autoGlossary = true,
  reflect = true,
  condense = false,
}: LlmCallInput): { base: number; max: number } {
  if (lines <= 0 || quality === 'agent') return { base: 0, max: 0 };
  const llm = provider?.id === 'openai';
  const fits = quality === 'autofit' || quality === 'cinematic';
  let perLine = 0;
  let glossary = 0;
  if (llm) {
    perLine += 1;
    if (reflect) perLine += REFINE_CALLS;
    if (autoGlossary) glossary = 1;
  } else if (fits) {
    perLine += REFINE_CALLS; // the LLM translator skips this pass (already_llm)
  }
  const optional = (fits ? FIT_ATTEMPTS : 0) + (condense ? CONDENSE_ATTEMPTS : 0);
  const base = (perLine * lines + glossary) * targets;
  return { base, max: base + optional * lines * targets };
}

function CallEstimate({ base, max }: { base: number; max: number }) {
  const { i18n } = useTranslation();
  const xt = useXt();
  if (!max) return null;
  const n = (value: number) => value.toLocaleString(i18n.language);
  const text = !base
    ? xt('dub.llm_calls_upto', { max: n(max) })
    : max > base
      ? xt('dub.llm_calls_range', { base: n(base), max: n(max) })
      : xt('dub.llm_calls', { base: n(base) });
  return (
    <p data-slot="xelto-llm-calls" className="text-[11px] leading-snug text-muted-foreground">
      {text}
    </p>
  );
}

export function XeltoTranslationOptions({
  session,
  provider,
  locked,
}: {
  session: DubSession;
  provider?: TranslationEngine;
  locked: boolean;
}) {
  const { t } = useTranslation();
  const baseId = useId();
  if (session.quality === 'agent') return null;
  const rows = translationToggleRows(provider);
  const value = (row: ToggleRow) => session[row.key] ?? row.fallback;
  const code = translationTargetCode(session.target);
  const estimate = estimateLlmCalls({
    lines: session.segments.filter((segment) => (segment.text_original || segment.text)?.trim())
      .length,
    targets: 1 + (session.multiTargets || []).filter((item) => item.code !== code)
      .length,
    provider,
    quality: session.quality,
    autoGlossary: session.autoGlossary ?? true,
    reflect: session.reflectPass ?? true,
    condense: session.condenseSuggest ?? false,
  });
  return (
    <div data-slot="xelto-translation-options" className="space-y-1.5">
      {rows.map((row) => {
        const Icon = ICON[row.key];
        const id = `${baseId}-${row.key}`;
        return (
          <div key={row.key} className="flex items-center gap-2 text-xs">
            <Icon aria-hidden="true" className="size-3.5 shrink-0 text-muted-foreground" />
            <span id={id} className="min-w-0 truncate">
              {t(row.label)}
            </span>
            <DubInfoTip text={t(row.help)} />
            <Switch
              size="sm"
              className="ml-auto"
              aria-labelledby={id}
              checked={value(row)}
              disabled={locked}
              onCheckedChange={(checked) => setDubTranslationOptions({ [row.key]: checked })}
            />
          </div>
        );
      })}
      <CallEstimate {...estimate} />
    </div>
  );
}
