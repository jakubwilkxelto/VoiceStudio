// XELTO fork (G6.2): what the canvas knows about server runs, without React.
//
// A run's detail (GET /api/xelto/runs/{id}) carries every step's value and the
// workflow as it was run. A run of one step holds only the way to it, so the
// canvas lays the newest runs over each other, and compares each value's
// workflow with the current one to tell which no longer match.
import {
  parseWorkflowLibrary,
  type StepKind,
  type WorkflowConnection,
  type WorkflowStep,
} from '@/features/workflows/workflow-model';

export type RunMode = 'all' | 'changed' | 'step' | 'from';
export interface RunDocument {
  steps: WorkflowStep[];
  connections: WorkflowConnection[];
}
export type StepValue =
  | { kind: 'text'; text: string; chars: number; url: string }
  | { kind: 'audio'; url: string };
export interface StepEntry {
  state: 'waiting' | 'running' | 'done' | 'failed' | 'cancelled';
  kind?: StepKind;
  branch?: 'yes' | 'no';
  ms?: number;
  error?: string;
  reused?: boolean;
  value?: StepValue;
}
export interface RunResult {
  step?: string;
  title?: string;
  step_kind?: StepKind;
  kind: 'text' | 'audio';
  text?: string;
  url?: string;
}
export interface RunItem {
  name: string;
  state: 'ready' | 'running' | 'done' | 'failed' | 'cancelled';
  step_id?: string;
  error?: string;
  output?: RunResult;
  outputs?: RunResult[];
  steps: Record<string, StepEntry>;
}
export interface RunDetail {
  id: string;
  status: 'queued' | 'running' | 'done' | 'failed' | 'cancelled';
  error: string | null;
  mode: RunMode | null;
  target: string | null;
  document: RunDocument | null;
  values_kept: boolean;
  created_at: number;
  items: RunItem[];
}

/** A step's value as the canvas shows it: with the workflow it came from. */
export interface ShownEntry extends StepEntry {
  from: RunDocument | null;
  /** The value's file is still on the server. */
  kept: boolean;
}

export const INPUT_KINDS: readonly string[] = ['start', 'audio'];
const NOT_RUNNABLE: readonly string[] = [...INPUT_KINDS, 'end', 'condition', 'call'];

export function isLive(run: Pick<RunDetail, 'status'> | undefined): boolean {
  return run?.status === 'queued' || run?.status === 'running';
}

export function canRunAlone(kind: string): boolean {
  return !NOT_RUNNABLE.includes(kind);
}

export function inputStep(document: RunDocument): WorkflowStep | undefined {
  return document.steps.find((step) => INPUT_KINDS.includes(step.kind));
}

// ── what a step does

const COSMETIC = new Set(['id', 'position', 'title']);

const loaded = new WeakMap<RunDocument, RunDocument>();

/**
 * The workflow as the editor would load it. Loading writes every setting's default,
 * so a workflow just made and the same one after a refresh differ only in that.
 */
function asLoaded(document: RunDocument): RunDocument {
  const known = loaded.get(document);
  if (known) return known;
  const library = { version: 1, activeId: 'w', documents: [{ ...document, id: 'w', name: 'w' }] };
  const parsed = parseWorkflowLibrary(JSON.stringify(library), 'w').documents[0];
  loaded.set(document, parsed);
  return parsed;
}

function plain(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(plain);
  if (!value || typeof value !== 'object') return value;
  return Object.fromEntries(
    Object.entries(value)
      .filter(([, entry]) => entry !== undefined && entry !== null && entry !== '')
      .sort(([a], [b]) => (a < b ? -1 : 1))
      .map(([key, entry]) => [key, plain(entry)]),
  );
}

function settings(step: WorkflowStep): unknown {
  return plain(Object.fromEntries(Object.entries(step).filter(([key]) => !COSMETIC.has(key))));
}

/** Everything a step's value depends on inside the workflow: it and all steps before it. */
export function fingerprint(document: RunDocument, id: string): string {
  return print(asLoaded(document), id, []);
}

function print(document: RunDocument, id: string, path: string[]): string {
  const step = document.steps.find((item) => item.id === id);
  if (!step || path.includes(id)) return '';
  const before = document.connections
    .filter((edge) => edge.target === id)
    .map((edge) => [print(document, edge.source, [...path, id]), edge.sourceHandle ?? ''])
    .sort((a, b) => (a.join() < b.join() ? -1 : 1));
  return JSON.stringify([settings(step), before]);
}

export function isStale(document: RunDocument, id: string, entry: ShownEntry): boolean {
  return (
    entry.state === 'done' &&
    entry.from !== null &&
    fingerprint(document, id) !== fingerprint(entry.from, id)
  );
}

/** `id` and every step before it. */
export function wayTo(document: RunDocument, id: string): Set<string> {
  const found = new Set([id]);
  const waiting = [id];
  while (waiting.length) {
    const current = waiting.pop();
    for (const edge of document.connections)
      if (edge.target === current && !found.has(edge.source)) {
        found.add(edge.source);
        waiting.push(edge.source);
      }
  }
  return found;
}

// ── laying runs over each other

function sameClips(a: RunDetail, b: RunDetail): boolean {
  return (
    a.items.length === b.items.length &&
    a.items.every((item, index) => item.name === b.items[index].name)
  );
}

/**
 * One clip's steps as the canvas shows them. `runs` is newest first; older ones
 * only fill what the newest does not say, and only when they ran the same clips.
 */
export function shownSteps(runs: RunDetail[], clip: number): Record<string, ShownEntry> {
  const newest = runs[0];
  const item = newest?.items[clip];
  if (!item) return {};
  const shown: Record<string, ShownEntry> = {};
  for (const run of [...runs].reverse()) {
    if (run !== newest && !sameClips(run, newest)) continue;
    for (const [id, entry] of Object.entries(run.items[clip]?.steps ?? {}))
      shown[id] = { ...entry, from: run.document, kept: run.values_kept };
  }
  if (isLive(newest) && ['ready', 'running'].includes(item.state) && newest.document) {
    const asked = newest.mode === 'step' && newest.target ? wayTo(newest.document, newest.target) : null;
    for (const step of newest.document.steps)
      if (canRunAlone(step.kind) && !item.steps[step.id] && (!asked || asked.has(step.id)))
        shown[step.id] = { state: 'waiting', from: newest.document, kept: true };
  }
  return shown;
}

/** The clip's finished results: those of the newest run that was not of a single step. */
export function shownResults(runs: RunDetail[], clip: number): RunResult[] {
  const run = runs.find((item) => item.mode !== 'step');
  if (!run || !sameClips(run, runs[0])) return [];
  const item = run.items[clip];
  return item?.outputs ?? (item?.output ? [item.output] : []);
}

/** How many of the newest runs to show: back to the last that covered the whole workflow. */
export function shownCount(
  runs: readonly { mode: RunMode | null; status: string }[],
  limit = 6,
): number {
  const whole = runs.findIndex((run) => run.mode !== 'step' && run.status === 'done');
  return Math.min(whole < 0 ? runs.length : whole + 1, limit);
}

// ── input of the next run

export type OwnInput = { base: string } | { text: true } | { media: string[] } | null;

/**
 * Where the next run's input comes from: the workflow's own text or recordings, an
 * earlier run's, or (null) the user has to give one. A part of the workflow goes on
 * with what the canvas shows, so its clips stay the ones being looked at.
 */
export function ownInput(
  document: RunDocument,
  runs: RunDetail[],
  partial: boolean,
  noBase = false,
): OwnInput {
  const input = inputStep(document);
  if (!input) return null;
  const shown = runs[0];
  const usable =
    !noBase &&
    shown?.values_kept &&
    shown.document &&
    fingerprint(shown.document, input.id) === fingerprint(document, input.id)
      ? { base: shown.id }
      : null;
  if (partial && usable) return usable;
  if (input.kind === 'start')
    return input.scripts?.length || input.text.trim() ? { text: true } : usable;
  const media = (input.media ?? []).map((file) => file.id);
  if (!media.length) return usable;
  return usable && shown.items.length === media.length ? usable : { media };
}
