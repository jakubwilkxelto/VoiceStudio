import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

const mock = vi.hoisted(() => ({ apiJson: vi.fn(), apiFetch: vi.fn(), navigate: vi.fn() }));
vi.mock('@/lib/api/client', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/lib/api/client')>()),
  apiJson: mock.apiJson,
  apiFetch: mock.apiFetch,
}));
vi.mock('@tanstack/react-router', () => ({ useNavigate: () => mock.navigate }));
vi.mock('react-i18next', async (importOriginal) => ({
  ...(await importOriginal<typeof import('react-i18next')>()),
  useTranslation: () => ({ t: (key: string, options?: { count?: number }) => (options?.count !== undefined ? `${key}:${options.count}` : key) }),
}));

import { makeStep, parseWorkflowLibrary, stepSetupIssue } from '@/features/workflows/workflow-model';
import { compileWorkflow } from '@/features/workflows/workflow-runtime';
import { XeltoUserContext, type XeltoUser } from './session';
import {
  XeltoMcpServers,
  XeltoToolStepFields,
  setXeltoServerSteps,
  xeltoIsDraft,
  xeltoMcpSummary,
} from './workflow-tool-steps';

const USER: XeltoUser = { sub: 's', username: 'u', name: '', email: '', roles: [], is_admin: false };
const TOOL = { name: 'weather', description: 'd', method: 'POST' as const, url: 'https://api.test', headers: [], body: '', extract: '' };

function route(handlers: Record<string, unknown>) {
  mock.apiJson.mockImplementation(async (path: string) => {
    if (path in handlers) {
      const value = handlers[path];
      if (value instanceof Error) throw value;
      return value;
    }
    throw new Error(`unexpected ${path}`);
  });
}

async function settle() {
  await act(async () => {
    for (let i = 0; i < 5; i += 1) await Promise.resolve();
  });
}

afterEach(() => {
  cleanup();
  setXeltoServerSteps(false);
  mock.apiJson.mockReset();
  mock.apiFetch.mockReset();
});

describe('Agent step', () => {
  const agent = (text: string, http_tools = [TOOL]) => ({
    ...makeStep('agent', { x: 0, y: 0 }),
    text,
    agent: { mcp_servers: [], http_tools, max_steps: 6 },
  });

  it('stays a draft without server runs, as upstream ships it', () => {
    expect(stepSetupIssue(agent('Summarise.'))).toBe('draft');
    expect(xeltoIsDraft('agent')).toBe(true);
    expect(xeltoIsDraft('call')).toBe(true);
  });

  it('runs on the server once there are server runs', () => {
    setXeltoServerSteps(true);
    expect(xeltoIsDraft('agent')).toBe(false);
    expect(stepSetupIssue(agent('Summarise.'))).toBeNull();
    expect(stepSetupIssue(agent(' '))).toBe('agent');
    expect(stepSetupIssue(agent('x', [{ ...TOOL, name: 'Bad Name' }]))).toBe('agent');
    expect(stepSetupIssue(agent('x', [TOOL, TOOL]))).toBe('agent');
    expect(stepSetupIssue(agent('x', [{ ...TOOL, url: '' }]))).toBe('agent');
  });

  it('keeps its settings through the library parser', () => {
    const step = agent('Summarise.');
    const library = parseWorkflowLibrary(
      JSON.stringify({ version: 1, activeId: 'w', documents: [{ id: 'w', name: 'W', updatedAt: 0, steps: [step], connections: [] }] }),
      'Untitled',
    );
    expect(library.documents[0].steps[0].agent).toEqual(step.agent);
  });

  it('shows its tools and warns when the LLM skill is not ready', async () => {
    setXeltoServerSteps(true);
    route({
      '/api/xelto/outbound': { enabled: true, agent: { ready: false, reason: 'disabled' } },
      '/api/xelto/mcp-servers': { servers: [{ id: 'kb', name: 'Knowledge', url: 'https://mcp.test', headers: [] }] },
    });
    const onChange = vi.fn();
    render(
      <XeltoUserContext.Provider value={USER}>
        <XeltoToolStepFields step={agent('Summarise.', [])} onChange={onChange} />
      </XeltoUserContext.Provider>,
    );
    await settle();
    expect(screen.getByText('workflow_tools.agent_skill_off')).toBeTruthy();
    fireEvent.click(screen.getByText('workflow_tools.agent_open_settings'));
    expect(mock.navigate).toHaveBeenCalledWith({ to: '/settings/models/$family', params: { family: 'llm' } });
    fireEvent.click(screen.getByLabelText('Knowledge'));
    expect(onChange).toHaveBeenLastCalledWith({ agent: { mcp_servers: ['kb'], http_tools: [], max_steps: 6 } });
    fireEvent.click(screen.getByText('workflow_tools.agent_add_http_tool'));
    expect(onChange.mock.lastCall?.[0].agent.http_tools).toHaveLength(1);
  });
});

describe('MCP tool step', () => {
  const mcp = (config = { server: 'kb', tool: 'lookup', arguments: '{}' }) => ({
    ...makeStep('mcp', { x: 0, y: 0 }),
    mcp: config,
  });

  it('needs a server and a tool, and never runs in the browser', () => {
    expect(stepSetupIssue(mcp())).toBeNull();
    expect(stepSetupIssue(mcp({ server: '', tool: 'x', arguments: '' }))).toBe('mcp');
    expect(stepSetupIssue({ ...makeStep('mcp', { x: 0, y: 0 }) })).toBe('mcp');
    expect(xeltoMcpSummary(mcp())).toBe('kb · lookup');
    const start = { ...makeStep('start', { x: 0, y: 0 }), text: 'Hi' };
    const step = mcp();
    const end = makeStep('end', { x: 0, y: 0 });
    expect(() =>
      compileWorkflow({
        id: 'w', name: 'W', updatedAt: 0, steps: [start, step, end],
        connections: [{ id: '1', source: start.id, target: step.id }, { id: '2', source: step.id, target: end.id }],
      }),
    ).toThrow('unsupported');
  });

  it('picks a server and one of its tools', async () => {
    route({
      '/api/xelto/outbound': { enabled: true },
      '/api/xelto/mcp-servers': { servers: [{ id: 'kb', name: 'Knowledge', url: 'https://mcp.test', headers: [] }] },
      '/api/xelto/mcp-servers/kb/tools': { tools: [{ name: 'lookup', description: 'Find a fact.', input_schema: { type: 'object' } }] },
    });
    const onChange = vi.fn();
    render(
      <XeltoUserContext.Provider value={USER}>
        <XeltoToolStepFields step={mcp({ server: 'kb', tool: '', arguments: '{}' })} onChange={onChange} />
      </XeltoUserContext.Provider>,
    );
    await settle();
    fireEvent.change(screen.getByDisplayValue('workflow_tools.mcp_choose_tool'), { target: { value: 'lookup' } });
    expect(onChange).toHaveBeenLastCalledWith({ mcp: { server: 'kb', tool: 'lookup', arguments: '{}' } });
  });
});

describe('XeltoMcpServers', () => {
  it('adds a server and checks its tools', async () => {
    route({
      '/api/xelto/mcp-servers': { servers: [{ id: 'kb', name: 'Knowledge', url: 'https://mcp.test/mcp', headers: [] }] },
      '/api/xelto/mcp-servers/kb/tools': { tools: [{ name: 'a' }, { name: 'b' }] },
    });
    mock.apiFetch.mockResolvedValue(new Response(null, { status: 204 }));
    render(<XeltoMcpServers />);
    await settle();
    fireEvent.click(screen.getByText('workflow_server.mcp_check'));
    await settle();
    expect(screen.getByText('workflow_server.mcp_tools_count:2')).toBeTruthy();
    fireEvent.change(screen.getByLabelText('workflow_server.mcp_id'), { target: { value: 'New One' } });
    fireEvent.change(screen.getByLabelText('workflow_server.mcp_name'), { target: { value: 'New' } });
    fireEvent.change(screen.getByLabelText('workflow_server.mcp_url'), { target: { value: 'https://mcp.test/x' } });
    fireEvent.click(screen.getByText('workflow_server.mcp_save'));
    await settle();
    const [path, init] = mock.apiFetch.mock.calls[0];
    expect(path).toBe('/api/xelto/mcp-servers/new-one');
    expect(JSON.parse(init.body)).toEqual({ name: 'New', url: 'https://mcp.test/x', headers: [] });
  });
});
