// XELTO fork V4: Design, engine-agnostic (ElevenLabs-style). Describe the
// voice, render a few variants on any engine that designs voices, keep one.
// The saved voice's sample is the chosen take, so it works in every cloning
// engine afterwards. Upstream's trait page stays at /design ("OmniVoice traits").
import { useQueryClient } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { CheckIcon, LoaderCircleIcon, SaveIcon, SparklesIcon, SquareIcon, WandSparklesIcon } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';
import { WorkspaceHeader } from '@/components/app-shell/workspace-header';
import { WaveformPlayer } from '@/components/waveform-player';
import { useEngines } from '@/hooks/use-engines';
import { Button, buttonVariants } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { LanguagePicker } from '@/features/clone/language-picker';
import { useDescription } from '@/features/design/use-description';
import { apiJson, audioUrl, describeError, isAbortError } from '@/lib/api/client';
import { generateClone } from '@/lib/api/generate';
import type { Profile } from '@/lib/api/types';
import { createObjectUrl, revokeObjectUrl } from '@/lib/audio/object-url';
import { queryKeys } from '@/lib/query';
import { acquireSynthesis } from '@/lib/synthesis-lock';
import { cn } from '@/lib/utils';
import { pickDesignSeed } from '@shared/utils/seed';
import { xeltoDescriptionStatus } from '../describe-status';
import { useXt } from '../i18n';
import { useXeltoUseInClone } from '../use-in-clone';
import { variantKeys } from '../voice-languages';
import {
  CHIP_GROUPS,
  VARIANT_COUNT,
  defaultDesignEngine,
  designEngines,
  fullDescription,
  lockForm,
  saveForm,
  toggleChip,
  variantInput,
  vocabularyOf,
} from './voice-design-model';

interface Variant {
  seed: number;
  historyId: string | null;
  src: string;
  objectUrl: string | null;
}

const SAMPLES: Record<string, string> = {
  en: 'en', english: 'en', pl: 'pl', polish: 'pl', cs: 'cs', czech: 'cs',
  de: 'de', german: 'de', es: 'es', spanish: 'es', fr: 'fr', french: 'fr',
};

/** A short sample line for the language (English when there is none). */
export function sampleKey(language: string): string {
  return `voice_design.sample_${SAMPLES[language.trim().toLowerCase()] ?? 'en'}`;
}

export function XeltoVoiceDesignPage() {
  const { t } = useTranslation();
  const xt = useXt();
  const client = useQueryClient();
  const useInClone = useXeltoUseInClone();
  const engines = useEngines();
  const candidates = designEngines(engines.data);
  const [engineId, setEngineId] = useState<string | null>(null);
  const engine = candidates.find((item) => item.id === engineId) ?? candidates.find(
    (item) => item.id === defaultDesignEngine(engines.data),
  ) ?? null;
  const vocabulary = vocabularyOf(engine);
  const [text, setText] = useState('');
  const [chips, setChips] = useState<string[]>([]);
  const description = fullDescription(text, chips);
  const [attrs, setAttrs] = useState<Record<string, string>>({});
  const mapper = useDescription((mapped, described) => {
    if (described === description.trim()) setAttrs(mapped);
  });
  // Map the description to OmniVoice traits: shown for tag engines, and saved
  // with every voice so it still opens on the trait page.
  const describeRef = useRef(mapper.describe);
  describeRef.current = mapper.describe;
  useEffect(() => {
    if (!description.trim()) setAttrs({});
    describeRef.current(description);
  }, [description]);

  const [language, setLanguage] = useState('English');
  const [sample, setSample] = useState<string | null>(null);
  const sampleText = sample ?? xt(sampleKey(language));
  const [variants, setVariants] = useState<Variant[]>([]);
  const [chosen, setChosen] = useState<number | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState('');
  const [saving, setSaving] = useState(false);
  const abort = useRef<AbortController | null>(null);

  const clearVariants = (list: Variant[]) => list.forEach((variant) => revokeObjectUrl(variant.objectUrl));
  const variantsRef = useRef(variants);
  variantsRef.current = variants;
  useEffect(() => () => {
    abort.current?.abort();
    clearVariants(variantsRef.current);
  }, []);

  const status = !description.trim()
    ? xt('voice_design.status_empty')
    : vocabulary === 'freeform'
      ? xt('voice_design.status_freeform', { engine: engine?.display_name ?? '' })
      : (xeltoDescriptionStatus({ t, xt, description, mapped: attrs, mapper, freeform: false }) ??
        (mapper.pending ? xt('voice_design.status_checking') : ''));

  const generate = async () => {
    if (!engine || !description.trim() || !sampleText.trim()) return;
    const release = acquireSynthesis();
    if (!release) {
      toast.error(xt('voice_design.busy'));
      return;
    }
    const controller = new AbortController();
    abort.current = controller;
    clearVariants(variants);
    setVariants([]);
    setChosen(null);
    setError(null);
    setRunning(true);
    try {
      for (let index = 0; index < VARIANT_COUNT && !controller.signal.aborted; index += 1) {
        const seed = pickDesignSeed(false, null);
        const result = await generateClone(
          variantInput({ engine: engine.id, vocabulary, description, attrs, language, text: sampleText, seed }),
          { signal: controller.signal },
        );
        const objectUrl = result.audioPath ? null : createObjectUrl(result.blob);
        const src = result.audioPath ? audioUrl(result.audioPath) : (objectUrl ?? '');
        setVariants((current) => [...current, { seed: result.seed ?? seed, historyId: result.id, src, objectUrl }]);
      }
    } catch (err) {
      if (!isAbortError(err)) setError(describeError(err));
    } finally {
      release();
      abort.current = null;
      setRunning(false);
    }
  };

  const save = async () => {
    const variant = chosen === null ? null : variants[chosen];
    if (!engine || !variant?.historyId || !name.trim()) return;
    setSaving(true);
    setError(null);
    try {
      const profile = await apiJson<Profile>('/profiles', {
        method: 'POST',
        body: saveForm({ name, engine: engine.id, description, attrs, language, seed: variant.seed }),
      });
      let locked = profile;
      try {
        locked = await apiJson<Profile>(`/profiles/${encodeURIComponent(profile.id)}/lock`, {
          method: 'POST',
          body: lockForm(variant.historyId),
        });
      } catch (err) {
        // Saved, but without the chosen take as its sample: say so instead of
        // letting the voice quietly render differently later.
        setError(xt('voice_design.lock_failed', { error: describeError(err) }));
      }
      await Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.profiles }),
        client.invalidateQueries({ queryKey: variantKeys.index }),
      ]);
      toast.success(xt('voice_design.saved', { name: name.trim() }), {
        description: xt('voice_design.saved_hint'),
        ...useInClone(locked),
      });
      setName('');
    } catch (err) {
      setError(describeError(err));
    } finally {
      setSaving(false);
    }
  };

  const canGenerate = Boolean(engine && description.trim() && sampleText.trim()) && !running;
  return (
    <div className="flex h-full min-h-0 flex-col">
      <WorkspaceHeader>
        <h1 className="text-sm font-medium">{xt('voice_design.title')}</h1>
        <Link to="/design" className={cn(buttonVariants({ size: 'sm', variant: 'ghost' }), 'ms-auto h-7')}>
          <WandSparklesIcon aria-hidden="true" />
          {xt('voice_design.traits_mode')}
        </Link>
      </WorkspaceHeader>
      <div className="@container/vd min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto grid max-w-6xl gap-6 p-4 @3xl/vd:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] @3xl/vd:p-6">
          <section className="flex min-w-0 flex-col gap-4" aria-label={xt('voice_design.describe')}>
            <div className="space-y-1.5">
              <Label htmlFor="xelto-vd-engine">{xt('voice_design.engine')}</Label>
              {candidates.length ? (
                <select
                  id="xelto-vd-engine"
                  className="h-9 w-full rounded-md border border-border/60 bg-background px-2 text-sm"
                  value={engine?.id ?? ''}
                  disabled={running}
                  onChange={(event) => setEngineId(event.target.value)}
                >
                  {candidates.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.display_name}
                    </option>
                  ))}
                </select>
              ) : (
                <p className="text-sm text-muted-foreground">
                  {xt('voice_design.no_engine')}{' '}
                  <a className="underline" href="#/settings/models/tts">
                    {xt('voice_design.open_models')}
                  </a>
                </p>
              )}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="xelto-vd-description">{xt('voice_design.describe')}</Label>
              <Textarea
                id="xelto-vd-description"
                rows={4}
                maxLength={2000}
                value={text}
                placeholder={xt('voice_design.describe_placeholder')}
                onChange={(event) => setText(event.target.value)}
              />
              <p className="text-xs text-muted-foreground" role="status">
                {status}
              </p>
            </div>
            <div className="space-y-2">
              {CHIP_GROUPS.map(({ group, chips: options }) => (
                <div key={group} className="flex flex-wrap items-center gap-1.5">
                  <span className="w-20 shrink-0 text-xs text-muted-foreground">{xt(`voice_design.group_${group}`)}</span>
                  {options.map((chip) => {
                    const on = chips.includes(chip.id);
                    return (
                      <button
                        key={chip.id}
                        type="button"
                        aria-pressed={on}
                        className={cn(
                          'rounded-full border px-2.5 py-0.5 text-xs transition-colors',
                          on
                            ? 'border-primary bg-primary/10 text-foreground'
                            : 'border-border/60 text-muted-foreground hover:text-foreground',
                        )}
                        onClick={() => setChips((current) => toggleChip(current, chip.id))}
                      >
                        {xt(`voice_design.chip_${chip.id}`)}
                      </button>
                    );
                  })}
                </div>
              ))}
            </div>
            <div className="grid gap-3 @md/vd:grid-cols-[12rem_minmax(0,1fr)]">
              <div className="space-y-1.5">
                <Label>{xt('voice_design.language')}</Label>
                <LanguagePicker
                  value={language}
                  onValueChange={(value) => {
                    setLanguage(value);
                    setSample(null);
                  }}
                  supportedOptions={engine?.supported_language_names ?? null}
                  disabled={running}
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="xelto-vd-sample">{xt('voice_design.sample')}</Label>
                <Textarea
                  id="xelto-vd-sample"
                  rows={2}
                  maxLength={400}
                  value={sampleText}
                  onChange={(event) => setSample(event.target.value)}
                />
              </div>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button className="flex-1 @md/vd:flex-none" disabled={!canGenerate} onClick={() => void generate()}>
                {running ? <LoaderCircleIcon className="animate-spin" /> : <SparklesIcon />}
                {running
                  ? xt('voice_design.generating', { done: variants.length, total: VARIANT_COUNT })
                  : xt(variants.length ? 'voice_design.generate_again' : 'voice_design.generate', { count: VARIANT_COUNT })}
              </Button>
              {running && (
                <Button variant="outline" onClick={() => abort.current?.abort()}>
                  <SquareIcon />
                  {xt('voice_design.stop')}
                </Button>
              )}
            </div>
            {error && (
              <p role="alert" className="text-sm text-destructive">
                {error}
              </p>
            )}
          </section>

          <section className="flex min-w-0 flex-col gap-3" aria-label={xt('voice_design.variants')}>
            <h2 className="text-sm font-medium">{xt('voice_design.variants')}</h2>
            {!variants.length && !running && (
              <p className="rounded-lg border border-dashed border-border/60 p-6 text-center text-sm text-muted-foreground">
                {xt('voice_design.variants_empty')}
              </p>
            )}
            <ol className="flex flex-col gap-2">
              {variants.map((variant, index) => (
                <li
                  key={`${variant.seed}-${index}`}
                  className={cn(
                    'rounded-lg border p-3',
                    chosen === index ? 'border-primary bg-primary/5' : 'border-border/60',
                  )}
                >
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <span className="text-sm font-medium">{xt('voice_design.variant', { number: index + 1 })}</span>
                    <Button
                      size="sm"
                      variant={chosen === index ? 'default' : 'outline'}
                      aria-pressed={chosen === index}
                      disabled={!variant.historyId}
                      onClick={() => setChosen(index)}
                    >
                      {chosen === index && <CheckIcon />}
                      {xt(chosen === index ? 'voice_design.chosen' : 'voice_design.choose')}
                    </Button>
                  </div>
                  <WaveformPlayer src={variant.src} source={`voice-design:${index}`} compact />
                </li>
              ))}
              {running && variants.length < VARIANT_COUNT && (
                <li className="flex items-center gap-2 rounded-lg border border-dashed border-border/60 p-3 text-sm text-muted-foreground">
                  <LoaderCircleIcon className="size-4 animate-spin" />
                  {xt('voice_design.variant', { number: variants.length + 1 })}
                </li>
              )}
            </ol>
            {chosen !== null && (
              <div className="space-y-2 rounded-lg border border-border/60 p-3">
                <Label htmlFor="xelto-vd-name">{xt('voice_design.name')}</Label>
                <div className="flex flex-wrap gap-2">
                  <Input
                    id="xelto-vd-name"
                    className="min-w-40 flex-1"
                    value={name}
                    maxLength={200}
                    onChange={(event) => setName(event.target.value)}
                  />
                  <Button disabled={saving || !name.trim()} onClick={() => void save()}>
                    {saving ? <LoaderCircleIcon className="animate-spin" /> : <SaveIcon />}
                    {xt('voice_design.save')}
                  </Button>
                </div>
                <p className="text-xs text-muted-foreground">{xt('voice_design.portable_hint')}</p>
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
