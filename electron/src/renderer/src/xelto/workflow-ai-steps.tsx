// XELTO fork (G6.4): the LLM, Voice Isolator and Sound Effect workflow steps, and
// the LLM as a translator. Server only, like the media steps
// (backend/xelto/workflows/llm_step.py, sound.py). Upstream files reach this
// module through thin `XELTO:` hooks.
import { EarIcon, SparklesIcon, TextQuoteIcon } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
// @ts-expect-error shared JSX component has no declaration file
import SearchableSelect from '@shared/components/SearchableSelect';
import { useXt } from './i18n';

export const XELTO_AI_KINDS = ['llm', 'isolate', 'sfx'] as const;
export const XeltoLlmIcon = TextQuoteIcon;
export const XeltoIsolateIcon = EarIcon;
export const XeltoSfxIcon = SparklesIcon;

// Mirror backend/xelto/workflows/llm_step.py and sound.py.
export const LLM_PRESETS = ['summarize', 'narrate', 'correct', 'custom'] as const;
export type LlmPreset = (typeof LLM_PRESETS)[number];
export const SFX_PLACES = ['before', 'after', 'under'] as const;
export type SfxPlace = (typeof SFX_PLACES)[number];
const MAX_NOTE = 5_000;
const MAX_PROMPT = 500;

export interface XeltoLlmConfig {
  preset: LlmPreset;
}
export interface XeltoSfxConfig {
  prompt: string;
  seconds: number;
  place: SfxPlace;
  gainDb: number;
}
export interface XeltoAiSettings {
  llm?: XeltoLlmConfig;
  sfx?: XeltoSfxConfig;
}
type AiStep = XeltoAiSettings & { kind: string; text?: string; provider?: string };

const SFX_DEFAULT: XeltoSfxConfig = { prompt: '', seconds: 4, place: 'before', gainDb: -6 };

function within(value: unknown, min: number, max: number, fallback: number): number {
  return typeof value === 'number' && Number.isFinite(value) ? Math.min(max, Math.max(min, value)) : fallback;
}

/**
 * Keeps these steps' settings through the library parser. A step without any gets
 * the defaults, which is also how a newly added one starts (`makeStep`).
 */
export function xeltoParseAiStep(step: Record<string, unknown>): XeltoAiSettings {
  const raw = (value: unknown) => (value && typeof value === 'object' ? value : {}) as Record<string, unknown>;
  if (step.kind === 'llm') {
    const preset = raw(step.llm).preset as LlmPreset;
    return { llm: { preset: LLM_PRESETS.includes(preset) ? preset : 'summarize' } };
  }
  if (step.kind === 'sfx') {
    const sfx = raw(step.sfx);
    return {
      sfx: {
        prompt: typeof sfx.prompt === 'string' ? sfx.prompt.slice(0, MAX_PROMPT) : '',
        seconds: within(sfx.seconds, 1, 30, SFX_DEFAULT.seconds),
        place: SFX_PLACES.includes(sfx.place as SfxPlace) ? (sfx.place as SfxPlace) : SFX_DEFAULT.place,
        gainDb: within(sfx.gainDb, -40, 0, SFX_DEFAULT.gainDb),
      },
    };
  }
  return {};
}

/** What a run would refuse, so the canvas says it first. */
export function xeltoAiIssue(step: AiStep): 'llm' | 'sfx' | null {
  if (step.kind === 'llm') return step.llm && (step.llm.preset !== 'custom' || step.text?.trim()) ? null : 'llm';
  if (step.kind === 'sfx') return step.sfx?.prompt.trim() ? null : 'sfx';
  return null;
}

/** The node's one-line summary: an effect's description. A preset's name needs `useXt` (XeltoAiSummary). */
export function xeltoAiSummary(step: AiStep): string {
  return step.kind === 'sfx' ? (step.sfx?.prompt ?? '') : '';
}

/** The LLM preset's name on its node. */
export function XeltoAiSummary({ step }: { step: AiStep }) {
  const xt = useXt();
  if (step.kind !== 'llm' || !step.llm) return null;
  return <span className="workflow-node__summary">{xt(`workflow_ai.preset_${step.llm.preset}`)}</span>;
}

const SELECT = { menuPortal: true, menuClassName: 'workflow-shared-select', buttonClassName: 'workflow-select-trigger' };

export function XeltoAiStepFields({
  step,
  onChange,
}: {
  step: AiStep;
  onChange(change: XeltoAiSettings & { text?: string }): void;
}) {
  if (step.kind === 'llm') return <LlmFields step={step} onChange={onChange} />;
  if (step.kind === 'sfx') return <SfxFields step={step} onChange={onChange} />;
  if (step.kind === 'isolate') return <Hint id="isolate_hint" />;
  if (step.kind === 'translate' && step.provider === 'openai') return <StyleField step={step} onChange={onChange} />;
  return null;
}

function Hint({ id }: { id: string }) {
  const xt = useXt();
  return <p className="text-xs text-muted-foreground">{xt(`workflow_ai.${id}`)}</p>;
}

function LlmFields({ step, onChange }: { step: AiStep; onChange(change: XeltoAiSettings & { text?: string }): void }) {
  const xt = useXt();
  const preset = step.llm?.preset ?? 'summarize';
  return (
    <div className="grid gap-2">
      <label>{xt('workflow_ai.task')}</label>
      <SearchableSelect
        value={preset}
        onChange={(next: LlmPreset) => onChange({ llm: { preset: next } })}
        options={LLM_PRESETS.map((value) => ({ value, label: xt(`workflow_ai.preset_${value}`) }))}
        ariaLabel={xt('workflow_ai.task')}
        {...SELECT}
      />
      <Hint id={`about_${preset}`} />
      <label className="grid gap-1">
        {xt(preset === 'custom' ? 'workflow_ai.instruction' : 'workflow_ai.note')}
        <Textarea
          rows={preset === 'custom' ? 6 : 3}
          maxLength={MAX_NOTE}
          value={step.text ?? ''}
          onChange={(event) => onChange({ text: event.target.value })}
        />
      </label>
    </div>
  );
}

function SfxFields({ step, onChange }: { step: AiStep; onChange(change: XeltoAiSettings): void }) {
  const { t } = useTranslation();
  const xt = useXt();
  const config = step.sfx ?? SFX_DEFAULT;
  const set = (change: Partial<XeltoSfxConfig>) => onChange({ sfx: { ...config, ...change } });
  return (
    <div className="grid gap-2">
      <label className="grid gap-1">
        {t('sfx.prompt_label')}
        <Textarea
          rows={3}
          maxLength={MAX_PROMPT}
          value={config.prompt}
          onChange={(event) => set({ prompt: event.target.value })}
        />
      </label>
      <Hint id="sfx_language" />
      <label>{xt('workflow_ai.place')}</label>
      <SearchableSelect
        value={config.place}
        onChange={(place: SfxPlace) => set({ place })}
        options={SFX_PLACES.map((value) => ({ value, label: xt(`workflow_ai.place_${value}`) }))}
        ariaLabel={xt('workflow_ai.place')}
        {...SELECT}
      />
      <label className="grid gap-1">
        {xt('workflow_ai.seconds')}
        <Input
          type="number"
          min={1}
          max={30}
          step={1}
          value={config.seconds}
          onChange={(event) => set({ seconds: within(Number(event.target.value), 1, 30, config.seconds) })}
        />
      </label>
      <label className="grid gap-1">
        {xt('workflow_ai.gain')}
        <Input
          type="number"
          min={-40}
          max={0}
          step={1}
          value={config.gainDb}
          onChange={(event) => set({ gainDb: within(Number(event.target.value), -40, 0, config.gainDb) })}
        />
      </label>
    </div>
  );
}

function StyleField({ step, onChange }: { step: AiStep; onChange(change: { text?: string }): void }) {
  const { t } = useTranslation();
  return (
    <label className="grid gap-1" title={t('dubStyle.help')}>
      {t('dubStyle.label')}
      <Textarea
        rows={3}
        maxLength={MAX_NOTE}
        value={step.text ?? ''}
        onChange={(event) => onChange({ text: event.target.value })}
      />
    </label>
  );
}
