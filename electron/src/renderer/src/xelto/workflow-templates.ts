// XELTO fork (G6.5): ready workflows built from the server steps, one for each way
// the canvas is meant to be used. Offered above upstream's own templates, only where
// runs happen on the server. Their input may be left empty: Run asks for it.
import { useTranslation } from 'react-i18next';
import {
  BookOpenIcon,
  ClapperboardIcon,
  EarIcon,
  MessageSquareIcon,
  WebhookIcon,
} from 'lucide-react';
import {
  makeStep,
  type StepKind,
  type WorkflowDocument,
  type WorkflowStep,
} from '@/features/workflows/workflow-model';
import { useXt } from './i18n';
import { useXeltoUser } from './session';
import { openXeltoWebhookPanel } from './workflow-server-run';

type Part = [kind: StepKind, settings?: Partial<WorkflowStep>];

const COLUMN = 290;
const ROW = 170;

function connect(source: WorkflowStep, target: WorkflowStep) {
  return { id: crypto.randomUUID(), source: source.id, target: target.id };
}

function place([kind, settings]: Part, column: number, row: number): WorkflowStep {
  return { ...makeStep(kind, { x: 40 + column * COLUMN, y: 80 + row * ROW }), ...settings };
}

/** Steps one after another. */
export function chain(name: string, parts: Part[]): WorkflowDocument {
  const steps = parts.map((part, index) => place(part, index, 0));
  return {
    id: crypto.randomUUID(),
    name,
    updatedAt: Date.now(),
    steps,
    connections: steps.slice(1).map((step, index) => connect(steps[index], step)),
  };
}

/** One input feeding several steps at once, all of them leading to one end. */
export function fan(name: string, input: Part, branches: Part[]): WorkflowDocument {
  const middle = (branches.length - 1) / 2;
  const start = place(input, 0, middle);
  const steps = branches.map((part, row) => place(part, 1, row));
  const end = place(['end'], 2, middle);
  return {
    id: crypto.randomUUID(),
    name,
    updatedAt: Date.now(),
    steps: [start, ...steps, end],
    connections: steps.flatMap((step) => [connect(start, step), connect(step, end)]),
  };
}

const dub = (language: string): Part => ['dub', { title: `Dubbing · ${language}`, dub: { language } }];

/** Shaped like upstream's groups in workflow-template-picker.tsx. */
export function useXeltoWorkflowTemplates() {
  const { t } = useTranslation();
  const xt = useXt();
  const user = useXeltoUser();
  if (!user) return [];
  const item = (
    id: string,
    icon: typeof EarIcon,
    selectIndex: number,
    build: (name: string) => WorkflowDocument,
  ) => {
    const name = xt(`workflow_templates.${id}`);
    return {
      id: `xelto_${id}`,
      name,
      icon,
      description: xt(`workflow_templates.${id}_about`),
      create: () => ({ document: build(name), selectIndex }),
    };
  };
  return [
    {
      group: xt('workflow_templates.group'),
      items: [
        item('dub_many', ClapperboardIcon, 1, (name) =>
          fan(name, ['audio'], [dub('English'), dub('Czech'), dub('German')]),
        ),
        item('narrate_summary', MessageSquareIcon, 2, (name) =>
          chain(name, [['start'], ['llm', { llm: { preset: 'summarize' } }], ['speak'], ['normalize'], ['end']]),
        ),
        item('document_book', BookOpenIcon, 1, (name) =>
          chain(name, [['start'], ['audiobook', { book: { format: 'mp3' } }], ['export', { export: {} }], ['end']]),
        ),
        item('from_app', WebhookIcon, 2, (name) => {
          // Its input comes from outside, so the address is the next thing needed.
          openXeltoWebhookPanel();
          return chain(name, [
            ['start'],
            ['translate', { sourceLanguage: 'Polish', language: 'English', provider: 'openai' }],
            ['speak'],
            ['end'],
          ]);
        }),
        item('clean_transcript', EarIcon, 1, (name) =>
          chain(name, [['audio'], ['isolate'], ['transcribe', { title: t('workflows.step_transcribe') }], ['end']]),
        ),
      ],
    },
  ];
}
