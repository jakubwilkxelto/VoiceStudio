// XELTO fork (G2): the server validates and runs saved workflows with a Python
// port of the editor's runtime (backend/xelto/workflows). These cases are the
// shared contract: tests/xelto_fork/test_workflow_compile.py runs the same file.
import { describe, expect, it } from 'vitest';
import fixtures from '../../../../../tests/xelto_fork/fixtures/workflow_compile.json';
import languages from '../../../../../backend/xelto/workflows/languages.json';
import type { WorkflowDocument, WorkflowStep } from '@/features/workflows/workflow-model';
import { compileWorkflow, matchesCondition } from '@/features/workflows/workflow-runtime';
import { TRANSLATION_TARGETS } from '@/lib/translation-targets';
import { LANGUAGE_VARIANTS } from '@/lib/language-variants';

interface Case {
  name: string;
  document: WorkflowDocument;
  error?: string;
  /** A server-only step (fork G2.2): what the editor's own runtime says instead. */
  browser_error?: string;
  steps?: string[];
  scripts?: number;
}

describe('server workflow parity', () => {
  for (const testCase of fixtures.cases as unknown as Case[]) {
    it(testCase.name, () => {
      const error = testCase.browser_error ?? testCase.error;
      if (error) {
        expect(() => compileWorkflow(testCase.document)).toThrow(error);
        return;
      }
      const plan = compileWorkflow(testCase.document);
      expect(plan.steps.map((step) => step.id)).toEqual(testCase.steps);
      if (testCase.scripts !== undefined) expect(plan.scripts).toHaveLength(testCase.scripts);
    });
  }

  it('matches conditions the same way', () => {
    for (const { match, phrase, value, result } of fixtures.conditions) {
      const step = { text: phrase, match } as WorkflowStep;
      expect(matchesCondition(step, value), `${match} ${phrase} ${value}`).toBe(result);
    }
  });

  it('maps picker languages to the codes the editor sends (regenerate languages.json on drift)', () => {
    expect(languages.targets).toEqual(
      Object.fromEntries(TRANSLATION_TARGETS.map((item) => [item.label, item.code])),
    );
    expect(languages.variants).toEqual(
      Object.fromEntries(
        Object.entries(LANGUAGE_VARIANTS).map(([name, variant]) => [name, variant.dialect]),
      ),
    );
  });
});
