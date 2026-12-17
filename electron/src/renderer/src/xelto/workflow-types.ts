// XELTO fork (G5.1): what each workflow step takes and gives, for the canvas's
// connection check and the step map. backend/xelto/workflows/step_types.json is
// the source; xelto/workflow-types.test.ts keeps this copy equal to it, and
// tests/xelto_fork/test_step_types.py keeps it equal to the server compiler.
import type { StepKind, WorkflowDocument } from '@/features/workflows/workflow-model';

export type ValueType = 'text' | 'audio' | 'speech' | 'book';
export const VALUE_TYPES: ValueType[] = ['text', 'audio', 'speech', 'book'];
export type StepRunner = 'both' | 'server' | 'draft';
export interface StepTypes {
  accepts: ValueType[];
  output: ValueType | 'same' | null;
  where: StepRunner;
}

const AUDIO: ValueType[] = ['audio', 'speech'];

export const STEP_TYPES: Record<StepKind, StepTypes> = {
  start: { accepts: [], output: 'text', where: 'both' },
  audio: { accepts: [], output: 'audio', where: 'both' },
  speak: { accepts: ['text'], output: 'speech', where: 'both' },
  transcribe: { accepts: AUDIO, output: 'text', where: 'both' },
  translate: { accepts: ['text'], output: 'text', where: 'both' },
  convert: { accepts: AUDIO, output: 'speech', where: 'both' },
  normalize: { accepts: ['speech'], output: 'speech', where: 'both' },
  condition: { accepts: ['text'], output: 'same', where: 'both' },
  http: { accepts: ['text'], output: 'text', where: 'server' },
  mcp: { accepts: ['text'], output: 'text', where: 'server' },
  agent: { accepts: ['text'], output: 'text', where: 'server' },
  call: { accepts: [], output: null, where: 'draft' },
  dub: { accepts: AUDIO, output: 'speech', where: 'server' },
  audiobook: { accepts: ['text'], output: 'book', where: 'server' },
  mix: { accepts: AUDIO, output: 'same', where: 'server' },
  export: { accepts: VALUE_TYPES, output: 'same', where: 'server' },
  llm: { accepts: ['text'], output: 'text', where: 'server' },
  isolate: { accepts: AUDIO, output: 'same', where: 'server' },
  sfx: { accepts: AUDIO, output: 'same', where: 'server' },
  end: { accepts: VALUE_TYPES, output: null, where: 'both' },
};

function produced(kind: StepKind, input: ValueType | null): ValueType | null {
  const output = STEP_TYPES[kind]?.output;
  if (output === 'same') return input;
  return output ?? null;
}

/**
 * The value type each step outputs, walking from the input step along the
 * edges. A step no path from the input reaches gets its fixed output type, or
 * nothing when it passes its input on ("same"): its type is not known yet.
 */
export function outputTypes(document: WorkflowDocument): Map<string, ValueType | null> {
  const byId = new Map(document.steps.map((step) => [step.id, step]));
  const result = new Map<string, ValueType | null>();
  const queue: string[] = [];
  for (const step of document.steps) {
    if (step.kind === 'start' || step.kind === 'audio') {
      result.set(step.id, produced(step.kind, null));
      queue.push(step.id);
    }
  }
  // Breadth-first along edges; a step keeps the first type that reaches it.
  while (queue.length) {
    const id = queue.shift()!;
    for (const edge of document.connections) {
      if (edge.source !== id || result.has(edge.target)) continue;
      const target = byId.get(edge.target);
      if (!target) continue;
      const input = result.get(id) ?? null;
      const accepts = STEP_TYPES[target.kind]?.accepts ?? [];
      // A step the value cannot enter passes nothing on.
      result.set(target.id, input && accepts.includes(input) ? produced(target.kind, input) : null);
      queue.push(target.id);
    }
  }
  for (const step of document.steps)
    if (!result.has(step.id)) result.set(step.id, produced(step.kind, null));
  return result;
}

/**
 * Whether `source` → `target` would make parallel branches meet before an end
 * (fork G6.3): that step would get two values for one clip. Branches of a
 * condition may rejoin, as a clip takes only one (compile.py `_check_joins`).
 */
export function createsJoin(document: WorkflowDocument, source: string, target: string): boolean {
  const kind = new Map(document.steps.map((step) => [step.id, step.kind]));
  const edges = [...document.connections, { source, target }];
  const after = (id: string) => [
    ...new Set(edges.filter((edge) => edge.source === id).map((edge) => edge.target)),
  ];
  const reach = (id: string) => {
    const found = new Set([id]);
    const waiting = [id];
    while (waiting.length)
      for (const next of after(waiting.pop()!))
        if (!found.has(next)) {
          found.add(next);
          waiting.push(next);
        }
    return [...found].filter((step) => kind.get(step) !== 'end');
  };
  return document.steps.some((step) => {
    const targets = after(step.id);
    if (step.kind === 'condition' || targets.length < 2) return false;
    const steps = targets.flatMap(reach);
    return new Set(steps).size !== steps.length;
  });
}

export interface ConnectionProblem {
  produced: ValueType;
  accepts: ValueType[];
}

/** Why `source` → `target` cannot run, or null when it can (or cannot be told yet). */
export function connectionProblem(
  document: WorkflowDocument,
  source: string,
  target: string,
): ConnectionProblem | null {
  const to = document.steps.find((step) => step.id === target);
  if (!to) return null;
  const value = outputTypes(document).get(source) ?? null;
  const accepts = STEP_TYPES[to.kind]?.accepts ?? [];
  if (value === null || accepts.includes(value)) return null;
  return { produced: value, accepts };
}
