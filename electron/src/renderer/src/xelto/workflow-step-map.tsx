// XELTO fork (G5.2): "Step map", a reference of what each workflow step takes
// and gives, so a chain can be planned before it is drawn. Built from the same
// table the canvas checks connections with (xelto/workflow-types.ts).
import { Fragment } from 'react';
import { useTranslation } from 'react-i18next';
import { ArrowRightIcon } from 'lucide-react';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { STEP_KINDS, type StepKind } from '@/features/workflows/workflow-model';
import { STEP_ICONS } from '@/features/workflows/workflow-step-node';
import { useXt } from './i18n';
import { useTypeNames } from './workflow-connection-rules';
import { STEP_TYPES, VALUE_TYPES } from './workflow-types';

/** Ready-made chains, each a valid workflow on the server. */
export const STEP_MAP_EXAMPLES: { id: string; steps: StepKind[] }[] = [
  { id: 'speech', steps: ['start', 'translate', 'speak', 'normalize', 'end'] },
  { id: 'dub', steps: ['audio', 'dub', 'mix', 'export', 'end'] },
  { id: 'book', steps: ['start', 'audiobook', 'export', 'end'] },
  { id: 'transcript', steps: ['audio', 'transcribe', 'translate', 'export', 'end'] },
];

export function XeltoStepMap({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t } = useTranslation();
  const xt = useXt();
  const typeNames = useTypeNames();
  const name = (kind: StepKind) => t(`workflows.step_${kind}`);
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>{xt('workflow_types.map_title')}</DialogTitle>
          <DialogDescription>{xt('workflow_types.map_description')}</DialogDescription>
        </DialogHeader>
        <section className="grid gap-1 text-sm" aria-label={xt('workflow_types.legend')}>
          <h3 className="font-medium">{xt('workflow_types.legend')}</h3>
          <ul className="grid gap-0.5">
            {VALUE_TYPES.map((type) => (
              <li key={type}>
                <strong>{xt(`workflow_types.type_${type}`)}</strong>
                {' · '}
                <span className="text-muted-foreground">{xt(`workflow_types.about_${type}`)}</span>
              </li>
            ))}
          </ul>
        </section>
        <table className="w-full text-left text-sm">
          <thead className="text-xs text-muted-foreground">
            <tr>
              <th className="py-1 pr-2 font-normal">{xt('workflow_types.col_step')}</th>
              <th className="py-1 pr-2 font-normal">{xt('workflow_types.col_takes')}</th>
              <th className="py-1 pr-2 font-normal">{xt('workflow_types.col_gives')}</th>
              <th className="py-1 font-normal">{xt('workflow_types.col_where')}</th>
            </tr>
          </thead>
          <tbody>
            {STEP_KINDS.map((kind) => {
              const types = STEP_TYPES[kind];
              const Icon = STEP_ICONS[kind];
              return (
                <tr key={kind} className="border-t">
                  <td className="py-1 pr-2">
                    <span className="flex items-center gap-2">
                      <Icon size={14} aria-hidden="true" />
                      {name(kind)}
                    </span>
                  </td>
                  <td className="py-1 pr-2">
                    {types.accepts.length ? typeNames(types.accepts) : xt('workflow_types.none')}
                  </td>
                  <td className="py-1 pr-2">
                    {types.output === 'same'
                      ? xt('workflow_types.same')
                      : types.output
                        ? typeNames([types.output])
                        : xt('workflow_types.none')}
                  </td>
                  <td className="py-1 text-muted-foreground">{xt(`workflow_types.where_${types.where}`)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <section className="grid gap-2 text-sm" aria-label={xt('workflow_types.examples')}>
          <h3 className="font-medium">{xt('workflow_types.examples')}</h3>
          {STEP_MAP_EXAMPLES.map((example) => (
            <div key={example.id} className="grid gap-1">
              <span className="text-muted-foreground">{xt(`workflow_types.example_${example.id}`)}</span>
              <span className="flex flex-wrap items-center gap-1">
                {example.steps.map((kind, index) => (
                  <Fragment key={`${kind}-${index}`}>
                    {index > 0 && <ArrowRightIcon size={12} aria-hidden="true" />}
                    <span className="rounded border px-1.5 py-0.5 text-xs">{name(kind)}</span>
                  </Fragment>
                ))}
              </span>
            </div>
          ))}
        </section>
      </DialogContent>
    </Dialog>
  );
}
