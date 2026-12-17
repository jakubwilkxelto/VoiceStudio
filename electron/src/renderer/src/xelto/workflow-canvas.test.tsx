import '@/i18n';
import i18next from 'i18next';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { ReactFlowProvider } from '@xyflow/react';
import { useState, type ReactNode } from 'react';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';

const mock = vi.hoisted(() => ({
  apiJson: vi.fn(),
  apiFetch: vi.fn(),
  loadMedia: vi.fn(),
  toast: { error: vi.fn(), success: vi.fn() },
}));
vi.mock('@/lib/api/client', async (original) => ({
  ...(await original<object>()),
  apiJson: mock.apiJson,
  apiFetch: mock.apiFetch,
}));
vi.mock('@/features/workflows/workflow-run-store', async (original) => ({
  ...(await original<object>()),
  loadWorkflowMedia: mock.loadMedia,
}));
vi.mock('sonner', () => ({ toast: mock.toast }));
vi.mock('@/components/now-playing-dock', () => ({
  PlayInDockButton: ({ src }: { src: string }) => <button type="button">play {src}</button>,
}));

import { ApiError } from '@/lib/api/client';
import {
  addWorkflowStepAfter,
  parseWorkflowLibrary,
  stepSetupIssue,
  type WorkflowDocument,
  type WorkflowStep,
} from '@/features/workflows/workflow-model';
import { WorkflowTitleBar } from '@/features/workflows/workflow-title-bar';
import { XeltoUserContext, type XeltoUser } from './session';
import { XeltoCanvasRunProvider, XeltoCanvasStatus } from './workflow-canvas-run';
import {
  fingerprint,
  isStale,
  ownInput,
  shownCount,
  shownResults,
  shownSteps,
  type RunDetail,
  type ShownEntry,
} from './workflow-canvas-model';
import { XeltoNodeResult, XeltoStepResult } from './workflow-node-result';
import { XeltoWorkflowsGate, useXeltoWorkflowSync } from './workflow-sync';
import { useXeltoWorkflowTemplates } from './workflow-templates';
import { setXeltoServerSteps } from './workflow-tool-steps';
import { createsJoin } from './workflow-types';

const USER: XeltoUser = { sub: 's', username: 'u', name: '', email: '', roles: [], is_admin: false };
const step = (id: string, kind: WorkflowStep['kind'], more: Partial<WorkflowStep> = {}): WorkflowStep => ({
  id, kind, position: { x: 0, y: 0 }, title: '', text: '', phone: '', ...more,
});
const link = (source: string, target: string, sourceHandle?: string) => ({
  id: `${source}-${target}`, source, target, sourceHandle,
});
const speech = (text = 'One', voiceId = 'v1'): WorkflowDocument => ({
  id: 'w1', name: 'Speech', updatedAt: 0,
  steps: [step('a', 'start', { text }), step('b', 'speak', { voiceId }), step('c', 'normalize'), step('z', 'end')],
  connections: [link('a', 'b'), link('b', 'c'), link('c', 'z')],
});
const run = (patch: Partial<RunDetail> = {}, document = speech()): RunDetail => ({
  id: 'r1', status: 'done', error: null, mode: 'changed', target: null, values_kept: true, created_at: 1,
  document: { steps: document.steps, connections: document.connections },
  items: [{
    name: '1', state: 'done', output: { kind: 'audio', url: '/r1/out' },
    steps: {
      a: { state: 'done', value: { kind: 'text', text: 'One', chars: 3, url: '/r1/a' } },
      b: { state: 'done', ms: 1500, value: { kind: 'audio', url: '/r1/b' } },
      c: { state: 'done', ms: 10, value: { kind: 'audio', url: '/r1/c' } },
    },
  }],
  ...patch,
});

beforeAll(async () => {
  await i18next.changeLanguage('en');
});
beforeEach(() => {
  window.localStorage.clear();
  for (const fn of [mock.apiJson, mock.apiFetch, mock.loadMedia, mock.toast.error]) fn.mockReset();
});
afterEach(() => {
  cleanup();
  setXeltoServerSteps(false);
  vi.useRealTimers();
});

describe('what the canvas shows', () => {
  const entry = (from: WorkflowDocument): ShownEntry => ({ state: 'done', from, kept: true });

  it('marks a step out of date when it or a step before it changed, not when it only looks different', () => {
    const before = speech();
    expect(isStale(speech(), 'c', entry(before))).toBe(false);
    expect(isStale(speech('Two'), 'c', entry(before))).toBe(true);
    const later = speech();
    later.steps[2] = { ...later.steps[2], targetDb: -6 };
    expect(isStale(later, 'b', entry(before))).toBe(false);
    expect(isStale(later, 'c', entry(before))).toBe(true);
    const moved = speech();
    moved.steps[1] = { ...moved.steps[1], title: 'Reader', position: { x: 9, y: 9 } };
    expect(isStale(moved, 'c', entry(before))).toBe(false);
  });

  it('sees no change in the defaults written when a workflow is loaded', () => {
    const fresh = speech();
    const library = { version: 1, activeId: 'w1', documents: [fresh] };
    const loaded = parseWorkflowLibrary(JSON.stringify(library), 'Untitled').documents[0];
    expect(loaded.steps[1].speed).toBe(1);
    expect(fingerprint(loaded, 'c')).toBe(fingerprint(fresh, 'c'));
    // Nested settings too: a dubbing step made from a template, then the page refreshed.
    const made = { ...fresh, steps: [step('a', 'audio'), step('b', 'dub', { dub: { language: 'English' } }), step('c', 'agent', { text: 'x' })] };
    const again = parseWorkflowLibrary(JSON.stringify({ ...library, documents: [made] }), 'Untitled').documents[0];
    expect(again.steps[1].dub).toHaveProperty('preserveBackground', false);
    expect(fingerprint(again, 'c')).toBe(fingerprint(made, 'c'));
  });

  it('lays a run of one step over the whole run before it', () => {
    const one = run({
      id: 'r2', mode: 'step', target: 'b',
      items: [{ name: '1', state: 'done', steps: { b: { state: 'done', value: { kind: 'audio', url: '/r2/b' } } } }],
    });
    const shown = shownSteps([one, run()], 0);
    expect(shown.b.value).toMatchObject({ url: '/r2/b' });
    expect(shown.c.value).toMatchObject({ url: '/r1/c' });
    expect(shownResults([one, run()], 0)).toEqual([{ kind: 'audio', url: '/r1/out' }]);
    expect(shownCount([one, run(), run()])).toBe(2);
    // Other clips: nothing of the older run belongs here.
    const other = { ...one, items: [{ ...one.items[0], name: 'other' }] };
    expect(shownSteps([other, run()], 0).c).toBeUndefined();
  });

  it('shows what a live run has not reached as waiting', () => {
    const live = run({ status: 'running', items: [{ name: '1', state: 'running', steps: { b: { state: 'running' } } }] });
    expect(Object.fromEntries(Object.entries(shownSteps([live, run()], 0)).map(([id, e]) => [id, e.state]))).toEqual({
      a: 'done', b: 'running', c: 'waiting',
    });
    const single = { ...live, mode: 'step' as const, target: 'b' };
    expect(shownSteps([single], 0).c).toBeUndefined();
  });

  it('takes the input from the workflow, from the run on screen, or asks', () => {
    expect(ownInput(speech(), [], false)).toEqual({ text: true });
    // A part goes on with the clips being looked at.
    expect(ownInput(speech(), [run()], true)).toEqual({ base: 'r1' });
    expect(ownInput(speech('New text'), [run()], true)).toEqual({ text: true });
    expect(ownInput(speech(''), [], false)).toBeNull();
    expect(ownInput(speech(''), [run({}, speech(''))], false)).toEqual({ base: 'r1' });
    expect(ownInput(speech(''), [run({ values_kept: false }, speech(''))], false)).toBeNull();
    const media = [{ id: 'm1', name: 'a.wav', type: '', size: 1 }];
    const audio = { ...speech(), steps: [step('a', 'audio', { media }), ...speech().steps.slice(1)] };
    expect(ownInput(audio, [], false)).toEqual({ media: ['m1'] });
    expect(ownInput(audio, [run({}, audio)], false)).toEqual({ base: 'r1' });
    expect(ownInput(audio, [run({}, audio)], false, true)).toEqual({ media: ['m1'] });
  });
});

describe('parallel branches', () => {
  const branches = (): WorkflowDocument => ({
    id: 'w', name: 'W', updatedAt: 0,
    steps: [step('a', 'start'), step('e', 'translate'), step('c', 'translate'), step('s', 'speak'), step('z', 'end'), step('q', 'condition')],
    connections: [link('a', 'e'), link('a', 'c'), link('e', 's')],
  });

  it('may meet at End only', () => {
    expect(createsJoin(branches(), 'c', 's')).toBe(true);
    expect(createsJoin(branches(), 'c', 'z')).toBe(false);
    expect(createsJoin({ ...branches(), connections: [...branches().connections, link('s', 'z')] }, 'c', 'z')).toBe(false);
  });

  it('do not limit the branches of a condition', () => {
    const doc = { ...branches(), connections: [link('a', 'q'), link('q', 'e', 'yes'), link('q', 'c', 'no'), link('e', 's')] };
    expect(createsJoin(doc, 'c', 's')).toBe(false);
  });

  it('start by adding a step after one that already leads somewhere, where the server runs it', () => {
    const doc = speech();
    expect(addWorkflowStepAfter(doc, 'speak', 'a').connections).toHaveLength(3);
    setXeltoServerSteps(true);
    const next = addWorkflowStepAfter(doc, 'speak', 'a');
    expect(next.connections.at(-1)).toMatchObject({ source: 'a', target: next.steps.at(-1)!.id });
  });
});

describe('new steps', () => {
  it('start usable, keep their settings on loading and say what is missing', () => {
    const doc = addWorkflowStepAfter(speech(), 'llm', 'z');
    const llm = doc.steps.at(-1)!;
    expect(llm.llm).toEqual({ preset: 'summarize' });
    expect(stepSetupIssue(llm)).toBeNull();
    expect(stepSetupIssue({ ...llm, llm: { preset: 'custom' } })).toBe('llm');
    expect(stepSetupIssue(step('x', 'sfx'))).toBe('sfx');
    const saved = {
      ...speech(),
      steps: [
        step('x', 'sfx', { sfx: { prompt: 'Bell', seconds: 99, place: 'after', gainDb: -3 } }),
        step('t', 'translate', { provider: 'openai' }),
      ],
    };
    const loaded = parseWorkflowLibrary(JSON.stringify({ version: 1, activeId: 'w1', documents: [saved] }), 'U').documents[0];
    expect(loaded.steps[0].sfx).toEqual({ prompt: 'Bell', seconds: 30, place: 'after', gainDb: -3 });
    expect(loaded.steps[1].provider).toBe('openai');
  });

  it('need no input of their own where Run asks for it', () => {
    expect(stepSetupIssue(step('a', 'start'))).toBe('scripts');
    setXeltoServerSteps(true);
    expect(stepSetupIssue(step('a', 'start'))).toBeNull();
    expect(stepSetupIssue(step('a', 'audio'))).toBeNull();
  });
});

// ── the page

function Editor({ document }: { document: WorkflowDocument }) {
  const [library] = useState({ version: 1, activeId: document.id, documents: [document] });
  useXeltoWorkflowSync(library, () => {});
  const blocked = document.steps.find((item) => stepSetupIssue(item));
  return (
    <XeltoCanvasRunProvider document={document}>
      <WorkflowTitleBar
        name="W" running={false} saved canDelete blocked={blocked ? { step: blocked, issue: stepSetupIssue(blocked)! } : null}
        onRename={() => {}} onRestoreName={() => {}} onSetUp={() => {}} onRun={() => {}} onDuplicate={() => {}} onDelete={() => {}}
      />
      <XeltoCanvasStatus />
      {document.steps.map((item) => (
        <section key={item.id} aria-label={`node ${item.id}`}>
          <XeltoNodeResult step={item} />
        </section>
      ))}
      <aside aria-label="inspector">
        <XeltoStepResult step={document.steps[1]} />
      </aside>
    </XeltoCanvasRunProvider>
  );
}

type Handler = unknown | ((init?: RequestInit) => unknown);
function serve(document: WorkflowDocument, handlers: Record<string, Handler>) {
  const all: Record<string, Handler> = {
    'GET /api/xelto/workflows': { library: { version: 1, activeId: document.id, documents: [document] }, revision: 1 },
    [`GET /api/xelto/runs?workflow=${document.id}&limit=6`]: { runs: [] },
    ...handlers,
  };
  mock.apiJson.mockImplementation(async (path: string, init?: RequestInit) => {
    const handler = all[`${init?.method ?? 'GET'} ${path}`];
    if (handler === undefined) throw new Error(`unexpected ${init?.method ?? 'GET'} ${path}`);
    return typeof handler === 'function' ? handler(init) : handler;
  });
}
const posted = () =>
  mock.apiJson.mock.calls.filter(([path, init]) => path.endsWith('/run') && init?.method === 'POST').map(([, init]) => init.body);
const open = async (document: WorkflowDocument, user: XeltoUser | null = USER) => {
  const wrapper = ({ children }: { children: ReactNode }) => (
    <XeltoUserContext.Provider value={user}>
      <XeltoWorkflowsGate>
        <ReactFlowProvider>{children}</ReactFlowProvider>
      </XeltoWorkflowsGate>
    </XeltoUserContext.Provider>
  );
  render(<Editor document={document} />, { wrapper });
  // The server's Run replaces upstream's once the library is registered.
  if (user) await screen.findByRole('button', { name: 'More ways to run' });
  return screen.findByRole('button', { name: 'Run workflow' });
};
const node = (id: string) => within(screen.getByRole('region', { name: `node ${id}` }));
const RUN = 'POST /api/xelto/workflows/w1/run';

describe('running from the canvas', () => {
  it('leaves the browser runner alone outside multi-user mode', async () => {
    await open(speech(), null);
    expect(mock.apiJson).not.toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: 'More ways to run' })).toBeNull();
    expect(node('b').queryByRole('button')).toBeNull();
  });

  it('shows the results of the last run when it opens', async () => {
    serve(speech(), {
      'GET /api/xelto/runs?workflow=w1&limit=6': { runs: [{ id: 'r1', mode: 'changed', status: 'done' }] },
      'GET /api/xelto/runs/r1': run(),
    });
    await open(speech());
    expect(await node('b').findByText('Done · 1.5 s')).toBeInTheDocument();
    expect(node('b').getByText(/play .*\/r1\/b/)).toBeInTheDocument();
    expect(node('z').getByText('Results: 1')).toBeInTheDocument();
  });

  it('runs what changed, follows the run and can stop it', async () => {
    const answers = [run({ status: 'running', items: [{ name: '1', state: 'running', steps: { b: { state: 'running' } } }] }), run()];
    serve(speech(), { [RUN]: { run_id: 'r1' }, 'GET /api/xelto/runs/r1': () => (answers.length > 1 ? answers.shift() : answers[0]) });
    fireEvent.click(await open(speech()));
    expect(await node('b').findByText('Running')).toBeInTheDocument();
    expect(node('c').getByText('Waiting')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Stop' })).toBeInTheDocument();
    expect(posted()).toEqual([JSON.stringify({ mode: 'changed' })]);
    expect(await node('c').findByText(/^Done/, undefined, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Run workflow' })).toBeEnabled();
  });

  it('runs one step, or from it, with the input already there', async () => {
    serve(speech(), {
      'GET /api/xelto/runs?workflow=w1&limit=6': { runs: [{ id: 'r1', mode: 'changed', status: 'done' }] },
      'GET /api/xelto/runs/r1': run(),
      'GET /api/xelto/runs/r2': run({ id: 'r2', mode: 'step', target: 'c' }),
      [RUN]: { run_id: 'r2' },
    });
    await open(speech());
    await node('c').findByText(/^Done/);
    fireEvent.click(node('c').getByRole('button', { name: 'Run this step: Normalize audio' }));
    await waitFor(() => expect(posted()).toHaveLength(1));
    expect(JSON.parse(posted()[0])).toEqual({ mode: 'step', step: 'c', base_run: 'r1' });
    await waitFor(() => expect(screen.getByRole('button', { name: 'Run workflow' })).toBeEnabled());
    fireEvent.click(within(screen.getByRole('complementary')).getByRole('button', { name: 'Run from here' }));
    await waitFor(() => expect(posted()).toHaveLength(2));
    expect(JSON.parse(posted()[1])).toMatchObject({ mode: 'from', step: 'b' });
  });

  it('sends the input again when the earlier run no longer has it', async () => {
    let first = true;
    serve(speech(), {
      'GET /api/xelto/runs?workflow=w1&limit=6': { runs: [{ id: 'r1', mode: 'changed', status: 'done' }] },
      'GET /api/xelto/runs/r1': run(),
      [RUN]: () => {
        if (!first) return { run_id: 'r1' };
        first = false;
        throw new ApiError(409, 'gone', { detail: 'gone', code: 'base_run' } as never);
      },
    });
    await open(speech());
    await node('c').findByText(/^Done/);
    fireEvent.click(node('c').getByRole('button', { name: /^Run this step/ }));
    await waitFor(() => expect(posted()).toHaveLength(2));
    expect(JSON.parse(posted()[1])).toEqual({ mode: 'step', step: 'c' });
    expect(mock.toast.error).not.toHaveBeenCalled();
  });

  it('asks for the input an empty workflow has none of', async () => {
    serve(speech(''), { [RUN]: { run_id: 'r1' }, 'GET /api/xelto/runs/r1': run({}, speech('')) });
    const button = await open(speech(''));
    expect(node('a').getByText('Asked for when you run')).toBeInTheDocument();
    fireEvent.click(button);
    const dialog = within(await screen.findByRole('dialog'));
    expect(posted()).toEqual([]);
    fireEvent.change(dialog.getByRole('textbox'), { target: { value: 'Hello' } });
    fireEvent.click(dialog.getByRole('button', { name: 'Run workflow' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(posted()).toEqual([JSON.stringify({ mode: 'changed', text: 'Hello' })]);
  });

  it('uploads the recordings added to the workflow', async () => {
    const media = [{ id: 'm1', name: 'talk.wav', type: 'audio/wav', size: 4 }];
    const audio: WorkflowDocument = {
      ...speech(), steps: [step('a', 'audio', { media }), step('b', 'transcribe'), step('z', 'end')],
      connections: [link('a', 'b'), link('b', 'z')],
    };
    mock.loadMedia.mockResolvedValue(new Blob(['wave'], { type: 'audio/wav' }));
    serve(audio, { [RUN]: { run_id: 'r1' }, 'GET /api/xelto/runs/r1': run({}, audio) });
    fireEvent.click(await open(audio));
    await waitFor(() => expect(posted()).toHaveLength(1));
    const form = posted()[0] as FormData;
    expect([form.get('mode'), (form.get('audio') as File).name]).toEqual(['changed', 'talk.wav']);
  });

  it('says what the server lacks and keeps Run off', async () => {
    const doc: WorkflowDocument = {
      ...speech(), steps: [step('a', 'start', { text: 'x' }), step('b', 'llm', { llm: { preset: 'summarize' } }), step('z', 'end')],
      connections: [link('a', 'b'), link('b', 'z')],
    };
    serve(doc, { 'GET /api/xelto/step-readiness': { llm: { ready: false, reason: 'no_provider' } } });
    const button = await open(doc);
    expect(await node('b').findByText('Not available')).toBeInTheDocument();
    expect(button).toBeDisabled();
    expect(screen.getByText('LLM needs setup')).toBeInTheDocument();
  });

  it('explains a refusal in words', async () => {
    serve(speech(), {
      [RUN]: () => {
        throw new ApiError(422, 'workflowRun.invalid_join', { detail: 'workflowRun.invalid_join', code: 'join' } as never);
      },
    });
    fireEvent.click(await open(speech()));
    await waitFor(() => expect(mock.toast.error).toHaveBeenCalledWith(expect.stringMatching(/^Parallel branches can only meet at End/)));
  });

  it('switches between the clips of a run', async () => {
    const two = run();
    two.items = [two.items[0], { name: 'second', state: 'failed', error: 'workflowRun.dub_failed', steps: { b: { state: 'failed', error: 'workflowRun.dub_failed' } } }];
    serve(speech(), {
      'GET /api/xelto/runs?workflow=w1&limit=6': { runs: [{ id: 'r1', mode: 'all', status: 'failed' }] },
      'GET /api/xelto/runs/r1': { ...two, status: 'failed', error: 'workflowRun.dub_failed' },
    });
    await open(speech());
    const select = await screen.findByRole('combobox', { name: 'Clip shown on the steps' });
    expect(node('b').getByText(/^Done/)).toBeInTheDocument();
    act(() => void fireEvent.change(select, { target: { value: '1' } }));
    expect(node('b').getByText('Failed')).toBeInTheDocument();
    expect(node('b').getByText('Dubbing failed on the server.')).toBeInTheDocument();
  });
});

describe('templates', () => {
  function List() {
    const groups = useXeltoWorkflowTemplates();
    return <output>{JSON.stringify(groups.flatMap((group) => group.items.map((item) => item.create().document)))}</output>;
  }

  it('build workflows that only lack a voice, and only where the server runs them', () => {
    render(<List />);
    expect(JSON.parse(screen.getByRole('status').textContent!)).toEqual([]);
    cleanup();
    setXeltoServerSteps(true);
    render(
      <XeltoUserContext.Provider value={USER}>
        <List />
      </XeltoUserContext.Provider>,
    );
    const documents = JSON.parse(screen.getByRole('status').textContent!) as WorkflowDocument[];
    expect(documents).toHaveLength(5);
    for (const doc of documents) {
      const issues = doc.steps.map((item) => stepSetupIssue(item)).filter(Boolean);
      expect(new Set(issues).size <= 1 && issues.every((issue) => issue === 'voice'), doc.name).toBe(true);
    }
    const dubbing = documents[0];
    expect(dubbing.steps.filter((item) => item.kind === 'dub').map((item) => item.dub?.language)).toEqual(['English', 'Czech', 'German']);
    expect(dubbing.connections).toHaveLength(6);
  });
});
