import { describe, expect, it } from 'vitest';
import table from '../../../../../backend/xelto/workflows/step_types.json';
import { STEP_KINDS, type WorkflowDocument, type WorkflowStep } from '@/features/workflows/workflow-model';
import { connectionProblem, outputTypes, STEP_TYPES } from './workflow-types';

const step = (id: string, kind: WorkflowStep['kind']): WorkflowStep => ({
  id, kind, position: { x: 0, y: 0 }, title: '', text: '', phone: '',
});

function chain(...kinds: WorkflowStep['kind'][]): WorkflowDocument {
  const steps = kinds.map((kind, index) => step(`s${index}`, kind));
  return {
    id: 'w', name: 'W', updatedAt: 0, steps,
    connections: steps.slice(1).map((target, index) => ({
      id: `e${index}`, source: steps[index].id, target: target.id,
    })),
  };
}

describe('workflow step types (fork G5.1)', () => {
  it('equal the shared table the server compiler is tested against', () => {
    expect(STEP_TYPES).toEqual(table.steps);
    expect(Object.keys(STEP_TYPES).sort()).toEqual([...STEP_KINDS].sort());
  });

  it('follow the value from the input step along the edges', () => {
    const types = outputTypes(chain('start', 'speak', 'mix', 'normalize'));
    expect([...types.values()]).toEqual(['text', 'speech', 'speech', 'speech']);
    expect(outputTypes(chain('audio', 'mix')).get('s1')).toBe('audio');
  });

  it('refuse speech into an audiobook and allow text', () => {
    const document = chain('start', 'speak', 'audiobook');
    expect(connectionProblem(document, 's1', 's2')).toEqual({ produced: 'speech', accepts: ['text'] });
    expect(connectionProblem(document, 's0', 's2')).toBeNull();
  });

  it('allow what cannot be told yet and refuse a book anywhere but export and end', () => {
    const loose: WorkflowDocument = { id: 'w', name: 'W', updatedAt: 0, connections: [],
      steps: [step('m', 'mix'), step('n', 'normalize'), step('b', 'audiobook'), step('e', 'export')] };
    expect(connectionProblem(loose, 'm', 'n')).toBeNull();
    expect(connectionProblem(loose, 'b', 'n')?.produced).toBe('book');
    expect(connectionProblem(loose, 'b', 'e')).toBeNull();
  });
});
