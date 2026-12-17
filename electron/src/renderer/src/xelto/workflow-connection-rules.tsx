// XELTO fork (G5.2): the canvas refuses a connection whose value the next step
// cannot take (speech into an Audiobook, a book into Normalize…) while it is
// being drawn, and says why when the mouse is released, instead of failing the
// run later. The rules are xelto/workflow-types.ts.
import { useCallback, useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import type { FinalConnectionState, IsValidConnection } from '@xyflow/react';
import { toast } from 'sonner';
import type { WorkflowDocument } from '@/features/workflows/workflow-model';
import { useXt } from './i18n';
import { connectionProblem, createsJoin, outputTypes, STEP_TYPES, type ValueType } from './workflow-types';

/** "text", "audio or speech": a list of value types in the user's language. */
export function useTypeNames() {
  const xt = useXt();
  return useCallback(
    (types: ValueType[]) =>
      types.map((type) => xt(`workflow_types.type_${type}`)).join(xt('workflow_types.or')),
    [xt],
  );
}

/** Steps that can come right before a step taking `accepts`, for the hint. */
function feeders(accepts: ValueType[]): string[] {
  return Object.entries(STEP_TYPES)
    .filter(([, types]) => {
      const out = types.output;
      return out !== null && out !== 'same' && accepts.includes(out);
    })
    .map(([kind]) => kind);
}

export function useXeltoConnectionRules(document: WorkflowDocument): {
  isValidConnection: IsValidConnection;
  onConnectEnd: (event: MouseEvent | TouchEvent, state: FinalConnectionState) => void;
} {
  const { t } = useTranslation();
  const xt = useXt();
  const typeNames = useTypeNames();
  const types = useMemo(() => outputTypes(document), [document]);
  const isValidConnection = useCallback<IsValidConnection>(
    (connection) => {
      if (connection.source === connection.target) return false;
      const to = document.steps.find((step) => step.id === connection.target);
      const value = types.get(connection.source) ?? null;
      if (to && value !== null && !(STEP_TYPES[to.kind]?.accepts ?? []).includes(value)) return false;
      return !createsJoin(document, connection.source, connection.target);
    },
    [document, types],
  );
  const onConnectEnd = useCallback(
    (_event: MouseEvent | TouchEvent, state: FinalConnectionState) => {
      if (state.isValid !== false || !state.fromNode || !state.toNode) return;
      const problem = connectionProblem(document, state.fromNode.id, state.toNode.id);
      const from = document.steps.find((step) => step.id === state.fromNode!.id);
      const to = document.steps.find((step) => step.id === state.toNode!.id);
      if (!from || !to) return;
      if (!problem) {
        if (createsJoin(document, from.id, to.id)) toast.error(xt('workflow_types.refused_join'));
        return;
      }
      const name = (kind: string) => t(`workflows.step_${kind}`);
      const before = feeders(problem.accepts).filter((kind) => STEP_TYPES[kind as keyof typeof STEP_TYPES].where !== 'draft');
      toast.error(
        xt('workflow_types.refused', {
          target: to.title || name(to.kind),
          accepts: typeNames(problem.accepts),
          source: from.title || name(from.kind),
          produced: typeNames([problem.produced]),
        }),
        before.length
          ? { description: xt('workflow_types.refused_hint', { steps: before.slice(0, 4).map(name).join(', ') }) }
          : undefined,
      );
    },
    [document, t, typeNames, xt],
  );
  return { isValidConnection, onConnectEnd };
}
