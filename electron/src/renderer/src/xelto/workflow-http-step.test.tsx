import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

const mock = vi.hoisted(() => ({ apiJson: vi.fn() }));
vi.mock('@/lib/api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/api/client')>()),
  apiJson: mock.apiJson,
}));
vi.mock('react-i18next', async (importOriginal) => ({
  ...(await importOriginal<typeof import('react-i18next')>()),
  useTranslation: () => ({ t: (key: string) => key }),
}));

import { compileWorkflow } from '@/features/workflows/workflow-runtime';
import {
  STEP_KINDS,
  makeStep,
  parseWorkflowLibrary,
  stepSetupIssue,
  type WorkflowStep,
} from '@/features/workflows/workflow-model';
import { XeltoUserContext, type XeltoUser } from './session';
import {
  XeltoHttpStepFields,
  useXeltoStepAvailable,
  xeltoHttpIssue,
  xeltoHttpSummary,
  type XeltoHttpConfig,
} from './workflow-http-step';

const USER: XeltoUser = { sub: 's', username: 'u', name: '', email: '', roles: [], is_admin: false };
const config = (change: Partial<XeltoHttpConfig> = {}): XeltoHttpConfig => ({
  method: 'POST',
  url: 'https://api.example.com/v1?q={{input}}',
  headers: [{ name: 'Authorization', value: 'Bearer {{secret.KEY}}' }],
  body: '{"text": {{input_json}}}',
  extract: 'data.text',
  ...change,
});

afterEach(() => {
  cleanup();
  mock.apiJson.mockReset();
});

describe('HTTP tool step', () => {
  it('is a step kind whose settings survive the library parser', () => {
    expect(STEP_KINDS).toContain('http');
    const step = { ...makeStep('http', { x: 0, y: 0 }), http: config() };
    const library = parseWorkflowLibrary(
      JSON.stringify({
        version: 1,
        activeId: 'w',
        documents: [{ id: 'w', name: 'W', updatedAt: 0, steps: [step], connections: [] }],
      }),
      'Untitled',
    );
    expect(library.documents[0].steps[0].http).toEqual(config());
  });

  it('needs a method and an address, with valid headers, like the server', () => {
    const step = (http?: XeltoHttpConfig) => ({ ...makeStep('http', { x: 0, y: 0 }), http });
    expect(stepSetupIssue(step())).toBe('http');
    expect(stepSetupIssue(step(config()))).toBeNull();
    expect(xeltoHttpIssue(step(config({ url: ' ' })))).toBe('http');
    expect(xeltoHttpIssue(step(config({ headers: [{ name: 'Host', value: 'x' }] })))).toBe('http');
    expect(xeltoHttpIssue(step(config({ headers: [{ name: 'X', value: 'a\nb' }] })))).toBe('http');
    expect(xeltoHttpIssue(step(config({ headers: [{ name: 'bad name', value: 'x' }] })))).toBe('http');
  });

  it('summarises the method and host', () => {
    expect(xeltoHttpSummary({ http: config() })).toBe('POST api.example.com');
    expect(xeltoHttpSummary({ http: config({ url: 'https://{{secret.HOST}}/x' }) })).toBe('POST x');
  });

  it('never runs in the browser', () => {
    const start = { ...makeStep('start', { x: 0, y: 0 }), text: 'Hi' };
    const http: WorkflowStep = { ...makeStep('http', { x: 0, y: 0 }), http: config() };
    const end = makeStep('end', { x: 0, y: 0 });
    const document = {
      id: 'w',
      name: 'W',
      updatedAt: 0,
      steps: [start, http, end],
      connections: [
        { id: '1', source: start.id, target: http.id },
        { id: '2', source: http.id, target: end.id },
      ],
    };
    expect(() => compileWorkflow(document)).toThrow('unsupported');
  });

  it('is offered in the palette only in multi-user mode', () => {
    let available: ((kind: string) => boolean) | undefined;
    function Probe() {
      available = useXeltoStepAvailable();
      return null;
    }
    render(
      <XeltoUserContext.Provider value={null}>
        <Probe />
      </XeltoUserContext.Provider>,
    );
    expect(available?.('http')).toBe(false);
    expect(available?.('speak')).toBe(true);
    cleanup();
    mock.apiJson.mockResolvedValue({ enabled: true });
    render(
      <XeltoUserContext.Provider value={USER}>
        <Probe />
      </XeltoUserContext.Provider>,
    );
    expect(available?.('http')).toBe(true);
  });

  it('edits the request and warns when outbound calls are off', async () => {
    mock.apiJson.mockResolvedValue({ enabled: false });
    const onChange = vi.fn();
    render(
      <XeltoUserContext.Provider value={USER}>
        <XeltoHttpStepFields step={{ kind: 'http', http: config({ headers: [] }) }} onChange={onChange} />
      </XeltoUserContext.Provider>,
    );
    expect(await screen.findByText('workflow_http.outbound_off')).toBeTruthy();
    fireEvent.change(screen.getByDisplayValue('https://api.example.com/v1?q={{input}}'), {
      target: { value: 'https://api.example.com/v2' },
    });
    expect(onChange).toHaveBeenLastCalledWith({ http: config({ headers: [], url: 'https://api.example.com/v2' }) });
    fireEvent.click(screen.getByText('workflow_http.add_header'));
    expect(onChange).toHaveBeenLastCalledWith({
      http: config({ headers: [{ name: '', value: '' }] }),
    });
    expect(screen.getByText('{{secret.NAME}}')).toBeTruthy();
  });

  it('renders nothing for other steps', () => {
    const { container } = render(<XeltoHttpStepFields step={{ kind: 'speak' }} onChange={vi.fn()} />);
    expect(container.innerHTML).toBe('');
  });
});
