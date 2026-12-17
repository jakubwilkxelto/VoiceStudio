// XELTO fork V4: the engine-agnostic Design page's logic, kept free of React so
// it is easy to test. A voice is described in words (plus optional trait chips),
// rendered as a few variants on an engine that designs voices, and the chosen
// variant is saved: the profile keeps the recipe, and its take is locked as the
// voice's sample, so every cloning engine can speak with it afterwards.
import type { CloneGenerateInput, EngineBackend, EnginesResponse, InstructVocabulary } from '@/lib/api/types';
import { DEFAULT_CLONE_SETTINGS } from '@/lib/store/clone-settings';
import { buildDesignInstruct } from '@shared/utils/voiceInstruct';

export const VARIANT_COUNT = 3;

/** Trait chips. Each adds an English phrase to the description, which free-form
 *  engines read as written and the OmniVoice describe parser maps to its tags. */
export const CHIP_GROUPS: { group: string; chips: { id: string; phrase: string }[] }[] = [
  { group: 'gender', chips: [
    { id: 'female', phrase: 'female' },
    { id: 'male', phrase: 'male' },
  ] },
  { group: 'age', chips: [
    { id: 'child', phrase: 'child' },
    { id: 'young', phrase: 'young adult' },
    { id: 'middle', phrase: 'middle-aged' },
    { id: 'elderly', phrase: 'elderly' },
  ] },
  { group: 'pitch', chips: [
    { id: 'low', phrase: 'low pitch' },
    { id: 'high', phrase: 'high pitch' },
  ] },
  { group: 'pace', chips: [
    { id: 'slow', phrase: 'slow, unhurried pace' },
    { id: 'fast', phrase: 'fast pace' },
  ] },
  { group: 'timbre', chips: [
    { id: 'warm', phrase: 'warm tone' },
    { id: 'bright', phrase: 'bright, clear tone' },
    { id: 'raspy', phrase: 'raspy voice' },
    { id: 'breathy', phrase: 'soft, breathy voice' },
  ] },
  { group: 'character', chips: [
    { id: 'calm', phrase: 'calm and reassuring' },
    { id: 'energetic', phrase: 'energetic and upbeat' },
    { id: 'narrator', phrase: 'confident narrator' },
    { id: 'whisper', phrase: 'whisper' },
  ] },
  { group: 'accent', chips: [
    { id: 'british', phrase: 'British accent' },
    { id: 'american', phrase: 'American accent' },
    { id: 'australian', phrase: 'Australian accent' },
    { id: 'indian', phrase: 'Indian accent' },
  ] },
];

const PHRASES = new Map(CHIP_GROUPS.flatMap(({ chips }) => chips.map((chip) => [chip.id, chip.phrase])));
const GROUP_OF = new Map(CHIP_GROUPS.flatMap(({ group, chips }) => chips.map((chip) => [chip.id, group])));

/** Toggle a chip; one chip per group (picking "male" drops "female"). */
export function toggleChip(selected: readonly string[], id: string): string[] {
  if (selected.includes(id)) return selected.filter((chip) => chip !== id);
  const group = GROUP_OF.get(id);
  return [...selected.filter((chip) => GROUP_OF.get(chip) !== group), id];
}

/** The description engines receive: the typed text, then the chips' phrases. */
export function fullDescription(text: string, chips: readonly string[]): string {
  const phrases = chips.map((id) => PHRASES.get(id)).filter(Boolean) as string[];
  return [text.trim().replace(/[\s,.;]+$/, ''), ...phrases].filter(Boolean).join(', ');
}

/** Installed engines that can design a voice from a description. */
export function designEngines(data: EnginesResponse | undefined): EngineBackend[] {
  return (data?.tts?.backends ?? []).filter(
    (backend) => backend.available && backend.supports_voice_design !== false,
  );
}

/** The engine to start with: Settings' engine when it designs, else the first that does. */
export function defaultDesignEngine(data: EnginesResponse | undefined): string | null {
  const engines = designEngines(data);
  return (engines.find((engine) => engine.id === data?.tts?.active) ?? engines[0])?.id ?? null;
}

export function vocabularyOf(engine: EngineBackend | null | undefined): InstructVocabulary {
  return engine?.instruct_vocabulary ?? 'tags';
}

/** OmniVoice tags for the mapped traits ('' when none were recognised). */
export function tagsFor(attrs: Record<string, string>): string {
  return buildDesignInstruct(attrs, '').instruct;
}

/** What `instruct` the engine gets: tags for a tag-list engine, the prose otherwise. */
export function instructFor(vocabulary: InstructVocabulary, description: string, attrs: Record<string, string>) {
  return vocabulary === 'freeform' ? description : tagsFor(attrs);
}

export interface VariantRequest {
  engine: string;
  vocabulary: InstructVocabulary;
  description: string;
  attrs: Record<string, string>;
  language: string;
  text: string;
  seed: number;
}

/** The `/generate` input of one variant: a design take (no reference) on the chosen engine. */
export function variantInput(request: VariantRequest): CloneGenerateInput {
  const defaults = DEFAULT_CLONE_SETTINGS;
  return {
    text: request.text,
    language: request.language || 'Auto',
    engine: request.engine,
    seed: request.seed,
    instruct: instructFor(request.vocabulary, request.description, request.attrs),
    instructVocabulary: request.vocabulary,
    designRecipe: { description: request.description, picks: {} },
    steps: null,
    cfg: defaults.cfg,
    speed: defaults.speed,
    tShift: defaults.tShift,
    posTemp: defaults.posTemp,
    classTemp: defaults.classTemp,
    layerPenalty: defaults.layerPenalty,
    denoise: defaults.denoise,
    postprocess: defaults.postprocess,
    duration: '',
  };
}

/** `POST /profiles` body for the chosen variant. The take is locked right after. */
export function saveForm(fields: {
  name: string;
  engine: string;
  description: string;
  attrs: Record<string, string>;
  language: string;
  seed: number;
}): FormData {
  const body = new FormData();
  body.set('name', fields.name.trim());
  body.set('kind', 'design');
  // Lock keeps a design profile's own seed, so the variant's seed is saved now.
  body.set('seed', String(fields.seed));
  body.set('vd_states', JSON.stringify(fields.attrs));
  body.set('instruct', tagsFor(fields.attrs));
  body.set('language', fields.language || 'Auto');
  body.set('design_recipe', JSON.stringify({ description: fields.description, picks: {} }));
  body.set('engine', fields.engine);
  return body;
}

/** `POST /profiles/{id}/lock` body: the chosen variant's take becomes the voice's sample. */
export function lockForm(historyId: string): FormData {
  const body = new FormData();
  body.set('history_id', historyId);
  return body;
}
