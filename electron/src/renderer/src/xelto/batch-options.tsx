// XELTO fork B5: the Dubbing editor's translation choices for Batch Dubbing.
//
// Upstream's batch always translates with "fast" and lets the recognizer guess
// the spoken language. These options go along as one JSON form field
// (`xelto_options`, validated by backend/xelto/batch_dub.py).
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { BookAIcon, GaugeIcon, MicIcon, PlusIcon, XIcon } from 'lucide-react';
import { getBridge } from '@/components/bridge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Switch } from '@/components/ui/switch';
import { LanguagePicker } from '@/features/clone/language-picker';
import { translationToggleRows } from '@/features/dub/dub-translation-toggles';
import { SettingRow } from '@/features/longform/setting-row';
import type { TranslationEngine } from '@/features/settings/translation-settings';
import { useEngines } from '@/hooks/use-engines';
import { translationTargetCode } from '@/lib/translation-targets';
import { LANG_CODES } from '@shared/utils/languages';
import { useXt } from './i18n';
import { LLM_ENGINE } from './llm-setup';
import { XeltoQualityHint } from './quality-hints';

const QUALITIES = ['fast', 'autofit', 'cinematic'] as const;
export type BatchQuality = (typeof QUALITIES)[number];

export interface BatchTerm {
  source: string;
  target: string;
  /** Target language code; empty applies to every target. */
  lang: string;
}

export interface BatchOptions {
  sourceLang: string;
  quality: BatchQuality;
  instructions: string;
  glossary: BatchTerm[];
  autoGlossary: boolean;
  reflect: boolean;
}

export const BATCH_DEFAULTS: BatchOptions = {
  sourceLang: '',
  quality: 'fast',
  instructions: '',
  glossary: [],
  autoGlossary: true,
  reflect: true,
};

/**
 * The form field, or `undefined` when nothing differs from upstream. Choices that
 * need an LLM are left out when none can apply them.
 */
export function batchOptionsJson(
  options: BatchOptions,
  langs: string[],
  llm: { translator: boolean; refine: boolean },
): string | undefined {
  const out: Record<string, unknown> = {};
  if (options.sourceLang) out.source_lang = options.sourceLang;
  const quality = llm.refine || llm.translator ? options.quality : 'fast';
  if (quality !== 'fast') out.quality = quality;
  if (llm.translator || quality !== 'fast') {
    if (options.instructions.trim()) out.instructions = options.instructions.trim();
    const glossary = options.glossary
      .map((term) => ({ ...term, source: term.source.trim(), target: term.target.trim() }))
      // A term for a language no longer selected would only be dead weight.
      .filter((term) => term.source && term.target && (!term.lang || langs.includes(term.lang)))
      .map(({ lang, ...term }) => (lang ? { ...term, lang } : term));
    if (glossary.length) out.glossary = glossary;
  }
  if (llm.translator) {
    if (!options.autoGlossary) out.auto_glossary = false;
    if (!options.reflect) out.reflect = false;
  }
  return Object.keys(out).length ? JSON.stringify(out) : undefined;
}

function isLlmTranslator(provider?: TranslationEngine): boolean {
  return provider?.id === LLM_ENGINE && (provider.ready ?? provider.installed);
}

export function useXeltoBatchOptions() {
  const [options, setOptions] = useState(BATCH_DEFAULTS);
  const { data } = useEngines();
  // `off` is a backend too: the one that stands for "no LLM".
  const refine = Boolean(data?.llm?.active && data.llm.active !== 'off');
  return {
    options,
    refine,
    set: (change: Partial<BatchOptions>) => setOptions((current) => ({ ...current, ...change })),
    request: (langs: string[], provider?: TranslationEngine) =>
      batchOptionsJson(options, langs, { translator: isLlmTranslator(provider), refine }),
  };
}

export function XeltoBatchOptions({
  state: { options, refine, set },
  langs,
  provider,
  disabled,
}: {
  state: ReturnType<typeof useXeltoBatchOptions>;
  /** Target language labels, as the page holds them. */
  langs: string[];
  provider?: TranslationEngine;
  disabled?: boolean;
}) {
  const { t } = useTranslation();
  const xt = useXt();
  const translator = isLlmTranslator(provider);
  const canRefine = refine || translator;
  const quality = canRefine ? options.quality : 'fast';
  const llmUsed = translator || quality !== 'fast';
  const auto = t('dub.num_speakers_auto');
  return (
    <section className="space-y-3 studio-panel p-3">
      <SettingRow icon={MicIcon} label={t('dub.source_language')}>
        <LanguagePicker
          ariaLabel={t('dub.source_language')}
          value={LANG_CODES.find((item) => item.code === options.sourceLang)?.label ?? auto}
          options={[auto, ...LANG_CODES.map((item) => item.label)]}
          disabled={disabled}
          onValueChange={(label) =>
            set({ sourceLang: LANG_CODES.find((item) => item.label === label)?.code ?? '' })
          }
        />
      </SettingRow>
      <div className="space-y-1.5">
        <SettingRow icon={GaugeIcon} label={t('settings.translate_quality')} wide>
          <span />
        </SettingRow>
        <div role="group" aria-label={t('settings.translate_quality')} className="grid grid-cols-3 gap-1">
          {QUALITIES.map((value) => (
            <Button
              key={value}
              size="xs"
              variant={quality === value ? 'secondary' : 'ghost'}
              // Long names ("Automatyczne dopasowanie") wrap instead of running into the next one.
              className="h-auto min-h-7 min-w-0 px-1 py-1 text-[11px] leading-tight whitespace-normal [overflow-wrap:anywhere]"
              aria-pressed={quality === value}
              disabled={disabled || (value !== 'fast' && !canRefine)}
              onClick={() => set({ quality: value })}
            >
              {t(`settings.translate_${value}`)}
            </Button>
          ))}
        </div>
        {canRefine ? (
          <XeltoQualityHint quality={quality} provider={provider} />
        ) : (
          <p className="px-1 text-[11px] leading-snug text-muted-foreground">{xt('batch.quality_needs_llm')}</p>
        )}
      </div>
      {llmUsed && (
        <>
          {translator &&
            translationToggleRows(provider)
              .filter((row) => row.key === 'autoGlossary' || row.key === 'reflectPass')
              .map((row) => {
                const key = row.key === 'autoGlossary' ? 'autoGlossary' : 'reflect';
                return (
                  <SettingRow key={row.key} icon={BookAIcon} label={t(row.label)} wide>
                    <Switch
                      size="sm"
                      aria-label={t(row.label)}
                      title={t(row.help)}
                      checked={options[key]}
                      disabled={disabled}
                      onCheckedChange={(checked) => set({ [key]: checked })}
                    />
                  </SettingRow>
                );
              })}
          <div className="space-y-1.5">
            <p className="text-[11px] font-medium text-muted-foreground">{t('dubStyle.label')}</p>
            <textarea
              dir="auto"
              rows={2}
              maxLength={5000}
              aria-label={t('dubStyle.label')}
              value={options.instructions}
              disabled={disabled}
              onChange={(event) => set({ instructions: event.target.value })}
              className="max-h-40 w-full resize-y rounded-lg border border-input bg-background/40 px-2.5 py-1.5 text-xs outline-none [field-sizing:content] focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
            />
          </div>
          <Glossary
            terms={options.glossary}
            langs={langs}
            disabled={disabled}
            onChange={(glossary) => set({ glossary })}
          />
        </>
      )}
      {/* The desktop watch folder uploads through the native helper, which has no field for these. */}
      {getBridge()?.watch && <p className="text-[11px] text-muted-foreground">{xt('batch.watch_note')}</p>}
    </section>
  );
}

function Glossary({
  terms,
  langs,
  disabled,
  onChange,
}: {
  terms: BatchTerm[];
  langs: string[];
  disabled?: boolean;
  onChange(terms: BatchTerm[]): void;
}) {
  const { t } = useTranslation();
  const xt = useXt();
  const change = (index: number, patch: Partial<BatchTerm>) =>
    onChange(terms.map((term, at) => (at === index ? { ...term, ...patch } : term)));
  return (
    <div className="space-y-1.5">
      <p className="text-[11px] font-medium text-muted-foreground" title={t('dub.glossary_title')}>
        {t('dub.glossary_label')}
      </p>
      {terms.map((term, index) => (
        <div key={index} className="flex flex-wrap items-center gap-1">
          <Input
            className="h-7 min-w-0 flex-1 text-xs"
            aria-label={t('glossary.source')}
            placeholder={t('glossary.source')}
            maxLength={300}
            value={term.source}
            disabled={disabled}
            onChange={(event) => change(index, { source: event.target.value })}
          />
          <Input
            className="h-7 min-w-0 flex-1 text-xs"
            aria-label={t('glossary.target')}
            placeholder={t('glossary.target')}
            maxLength={300}
            value={term.target}
            disabled={disabled}
            onChange={(event) => change(index, { target: event.target.value })}
          />
          {langs.length > 1 && (
            <select
              className="h-7 max-w-28 rounded-md bg-muted/40 px-1.5 text-xs"
              aria-label={t('dub.target_language')}
              value={term.lang}
              disabled={disabled}
              onChange={(event) => change(index, { lang: event.target.value })}
            >
              <option value="">{xt('batch.all_languages')}</option>
              {langs.map((label) => (
                <option key={label} value={translationTargetCode(label)}>
                  {label}
                </option>
              ))}
            </select>
          )}
          <Button
            size="icon-xs"
            variant="ghost"
            aria-label={`${t('common.delete')} ${term.source}`}
            disabled={disabled}
            onClick={() => onChange(terms.filter((_, at) => at !== index))}
          >
            <XIcon />
          </Button>
        </div>
      ))}
      <Button
        size="xs"
        variant="ghost"
        disabled={disabled || terms.length >= 200}
        onClick={() => onChange([...terms, { source: '', target: '', lang: '' }])}
      >
        <PlusIcon />
        {t('glossary.add_term')}
      </Button>
    </div>
  );
}
