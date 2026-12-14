// XELTO fork (G2.3): the MCP tool step and the executable Agent step. Both run
// only on the server (backend/xelto/workflows/mcp_client.py, agent.py); the
// editor's browser runtime refuses them. The Agent stays a draft wherever
// there are no server runs (desktop), exactly as upstream ships it.
import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from '@tanstack/react-router';
import { PlugIcon, PlusIcon, XIcon } from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { ApiError, apiFetch, apiJson } from '@/lib/api/client';
import { runRendererTask } from '@/lib/global-error-recovery';
import { useXt } from './i18n';
import { XeltoMediaStepFields, type XeltoMediaKind, type XeltoMediaSettings } from './workflow-media-steps';
import {
  XeltoHttpStepFields,
  XeltoOutboundOff,
  useXeltoOutbound,
  xeltoHttpIssue,
  xeltoParseStep,
  type XeltoHttpConfig,
} from './workflow-http-step';

export const XeltoMcpIcon = PlugIcon;

// ── server mode

let serverSteps = false;

/** Set by the workflow gate while a signed-in user edits (multi-user mode). */
export function setXeltoServerSteps(on: boolean): void {
  serverSteps = on;
}

export function xeltoServerSteps(): boolean {
  return serverSteps;
}

/** Palette: which kinds are drafts that cannot run anywhere here. */
export function xeltoIsDraft(kind: string): boolean {
  return kind === 'call' || (kind === 'agent' && !serverSteps);
}

// ── settings and their checks (mirror the server's validation)

export interface XeltoMcpConfig {
  server: string;
  tool: string;
  arguments: string;
}
export interface XeltoHttpTool extends XeltoHttpConfig {
  name: string;
  description: string;
}
export interface XeltoAgentConfig {
  mcp_servers: string[];
  http_tools: XeltoHttpTool[];
  max_steps: number;
}

const SERVER_ID = /^[a-z0-9_-]{1,40}$/;
const TOOL_NAME = /^[A-Za-z0-9_.\-/]{1,128}$/;
const HTTP_TOOL_NAME = /^[a-z0-9_]{1,40}$/;
export const MAX_AGENT_STEPS = 10;
export const MAX_HTTP_TOOLS = 10;

function str(value: unknown, max: number): string {
  return typeof value === 'string' ? value.slice(0, max) : '';
}

/** Keeps the MCP and Agent settings through the library parser. */
export function xeltoParseToolStep(step: Record<string, unknown>): {
  mcp?: XeltoMcpConfig;
  agent?: XeltoAgentConfig;
} {
  const raw = (value: unknown) =>
    (value && typeof value === 'object' ? value : {}) as Record<string, unknown>;
  if (step.kind === 'mcp') {
    const mcp = raw(step.mcp);
    return {
      mcp: { server: str(mcp.server, 40), tool: str(mcp.tool, 128), arguments: str(mcp.arguments, 20_000) },
    };
  }
  if (step.kind !== 'agent' || !step.agent) return {};
  const agent = raw(step.agent);
  const steps = Number(agent.max_steps);
  return {
    agent: {
      mcp_servers: Array.isArray(agent.mcp_servers)
        ? agent.mcp_servers.filter((id): id is string => typeof id === 'string').slice(0, 20)
        : [],
      http_tools: (Array.isArray(agent.http_tools) ? agent.http_tools : [])
        .slice(0, MAX_HTTP_TOOLS)
        .map((tool: unknown) => {
          const entry = raw(tool);
          return {
            ...xeltoParseStep({ kind: 'http', http: entry }).http!,
            name: str(entry.name, 40),
            description: str(entry.description, 1024),
          };
        }),
      max_steps: Number.isInteger(steps) ? Math.min(MAX_AGENT_STEPS, Math.max(1, steps)) : 6,
    },
  };
}

export function xeltoMcpIssue(step: { mcp?: XeltoMcpConfig }): 'mcp' | null {
  const config = step.mcp;
  return config && SERVER_ID.test(config.server) && TOOL_NAME.test(config.tool) ? null : 'mcp';
}

/** Draft outside server mode (upstream's behaviour); otherwise what the server checks. */
export function xeltoAgentIssue(step: { text: string; agent?: XeltoAgentConfig }): 'draft' | 'agent' | null {
  if (!serverSteps) return 'draft';
  if (!step.text.trim()) return 'agent';
  const tools = step.agent?.http_tools ?? [];
  const names = new Set(tools.map((tool) => tool.name));
  const bad =
    names.size !== tools.length ||
    tools.some((tool) => !HTTP_TOOL_NAME.test(tool.name) || xeltoHttpIssue({ http: tool }));
  return bad ? 'agent' : null;
}

export function xeltoMcpSummary(step: { mcp?: XeltoMcpConfig }): string {
  return step.mcp ? `${step.mcp.server} · ${step.mcp.tool}` : '';
}

// ── the user's MCP servers

export interface McpServerEntry {
  id: string;
  name: string;
  url: string;
  headers: { name: string; value: string }[];
}
export interface McpToolEntry {
  name: string;
  description: string;
  input_schema: Record<string, unknown>;
}

function useMcpServers() {
  const [servers, setServers] = useState<McpServerEntry[]>([]);
  const refresh = useCallback(async () => {
    try {
      setServers((await apiJson<{ servers: McpServerEntry[] }>('/api/xelto/mcp-servers')).servers);
    } catch {
      setServers([]);
    }
  }, []);
  useEffect(() => {
    void refresh();
  }, [refresh]);
  return { servers, refresh };
}

function useMcpTools(serverId: string) {
  const [tools, setTools] = useState<McpToolEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!SERVER_ID.test(serverId)) return;
    let cancelled = false;
    setTools(null);
    setError(null);
    apiJson<{ tools: McpToolEntry[] }>(`/api/xelto/mcp-servers/${serverId}/tools`).then(
      (result) => !cancelled && setTools(result.tools),
      (failure: unknown) =>
        !cancelled && setError(failure instanceof ApiError ? failure.detail : String(failure)),
    );
    return () => {
      cancelled = true;
    };
  }, [serverId]);
  return { tools, error };
}

function RunCode({ code }: { code: string }) {
  const xt = useXt();
  const key = code.startsWith('workflowRun.') ? `workflow_run.${code.slice(12)}` : '';
  return <span>{key ? xt(key, { defaultValue: code }) : code}</span>;
}

// ── inspector fields

type ToolStep = XeltoMediaSettings & {
  kind: string;
  text: string;
  mcp?: XeltoMcpConfig;
  agent?: XeltoAgentConfig;
};

export function XeltoToolStepFields({
  step,
  onChange,
}: {
  step: ToolStep;
  onChange(change: XeltoMediaSettings & { mcp?: XeltoMcpConfig; agent?: XeltoAgentConfig }): void;
}) {
  // Fork G4: the media steps' fields, through this hook rather than a new one.
  if (['dub', 'audiobook', 'mix', 'export'].includes(step.kind as XeltoMediaKind))
    return <XeltoMediaStepFields step={step} onChange={onChange} />;
  if (step.kind === 'mcp') return <McpStepFields step={step} onChange={onChange} />;
  if (step.kind === 'agent' && serverSteps) return <AgentStepFields step={step} onChange={onChange} />;
  return null;
}

const SELECT = 'h-8 rounded-md border bg-transparent px-2 text-sm';

function McpStepFields({
  step,
  onChange,
}: {
  step: ToolStep;
  onChange(change: { mcp: XeltoMcpConfig }): void;
}) {
  const xt = useXt();
  const { servers } = useMcpServers();
  const config = step.mcp ?? { server: '', tool: '', arguments: '{"text": {{input_json}}}' };
  const { tools, error } = useMcpTools(config.server);
  const set = (change: Partial<XeltoMcpConfig>) => onChange({ mcp: { ...config, ...change } });
  const chosen = tools?.find((tool) => tool.name === config.tool);
  return (
    <div className="grid gap-2">
      <p className="text-xs text-muted-foreground">{xt('workflow_http.server_only_note')}</p>
      <XeltoOutboundOff />
      {!servers.length && <p className="text-xs">{xt('workflow_tools.mcp_no_servers')}</p>}
      <label className="grid gap-1 text-sm">
        {xt('workflow_tools.mcp_server')}
        <select className={SELECT} value={config.server} onChange={(event) => set({ server: event.target.value, tool: '' })}>
          <option value="">{xt('workflow_tools.mcp_choose_server')}</option>
          {servers.map((server) => (
            <option key={server.id} value={server.id}>
              {server.name}
            </option>
          ))}
        </select>
      </label>
      <label className="grid gap-1 text-sm">
        {xt('workflow_tools.mcp_tool')}
        <select className={SELECT} value={config.tool} disabled={!tools?.length} onChange={(event) => set({ tool: event.target.value })}>
          <option value="">{xt('workflow_tools.mcp_choose_tool')}</option>
          {config.tool && !chosen && <option value={config.tool}>{config.tool}</option>}
          {(tools ?? []).map((tool) => (
            <option key={tool.name} value={tool.name}>
              {tool.name}
            </option>
          ))}
        </select>
        {error && (
          <span role="status" className="text-xs text-destructive">
            <RunCode code={error} />
          </span>
        )}
        {chosen?.description && <span className="text-xs text-muted-foreground">{chosen.description}</span>}
      </label>
      <label className="grid gap-1 text-sm">
        {xt('workflow_tools.mcp_arguments')}
        <Textarea rows={4} value={config.arguments} onChange={(event) => set({ arguments: event.target.value })} />
      </label>
      {chosen && (
        <details className="text-xs">
          <summary>{xt('workflow_tools.mcp_schema')}</summary>
          <pre className="max-h-40 overflow-auto whitespace-pre-wrap">{JSON.stringify(chosen.input_schema, null, 2)}</pre>
        </details>
      )}
    </div>
  );
}

const EMPTY_AGENT: XeltoAgentConfig = { mcp_servers: [], http_tools: [], max_steps: 6 };

function AgentStepFields({
  step,
  onChange,
}: {
  step: ToolStep;
  onChange(change: { agent: XeltoAgentConfig }): void;
}) {
  const xt = useXt();
  const navigate = useNavigate();
  const outbound = useXeltoOutbound();
  const { servers } = useMcpServers();
  const config = step.agent ?? EMPTY_AGENT;
  const set = (change: Partial<XeltoAgentConfig>) => onChange({ agent: { ...config, ...change } });
  const setTool = (index: number, change: Partial<XeltoHttpTool>) =>
    set({ http_tools: config.http_tools.map((tool, at) => (at === index ? { ...tool, ...change } : tool)) });
  return (
    <div className="grid gap-2">
      <p className="text-xs text-muted-foreground">{xt('workflow_http.server_only_note')}</p>
      {outbound?.agent && !outbound.agent.ready && (
        <div role="status" className="grid gap-1 text-xs">
          <span>{xt('workflow_tools.agent_skill_off')}</span>
          <div>
            <Button
              type="button"
              size="xs"
              variant="ghost"
              onClick={() =>
                runRendererTask('Open LLM settings', () =>
                  navigate({ to: '/settings/models/$family', params: { family: 'llm' } }),
                )
              }
            >
              {xt('workflow_tools.agent_open_settings')}
            </Button>
          </div>
        </div>
      )}
      <label className="grid gap-1 text-sm">
        {xt('workflow_tools.agent_max_steps')}
        <Input
          type="number"
          min={1}
          max={MAX_AGENT_STEPS}
          value={config.max_steps}
          onChange={(event) => set({ max_steps: Math.min(MAX_AGENT_STEPS, Math.max(1, Number(event.target.value) || 1)) })}
        />
      </label>
      <fieldset className="grid gap-1 text-sm">
        <legend>{xt('workflow_tools.agent_mcp_servers')}</legend>
        {!servers.length && <span className="text-xs text-muted-foreground">{xt('workflow_tools.mcp_no_servers')}</span>}
        {servers.map((server) => (
          <label key={server.id} className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={config.mcp_servers.includes(server.id)}
              onChange={(event) =>
                set({
                  mcp_servers: event.target.checked
                    ? [...config.mcp_servers, server.id]
                    : config.mcp_servers.filter((id) => id !== server.id),
                })
              }
            />
            {server.name}
          </label>
        ))}
      </fieldset>
      <fieldset className="grid gap-2 text-sm">
        <legend>{xt('workflow_tools.agent_http_tools')}</legend>
        {config.http_tools.map((tool, index) => (
          <div key={index} className="grid gap-1 rounded-md border p-2">
            <div className="flex items-center gap-1">
              <Input
                aria-label={xt('workflow_tools.agent_tool_name')}
                placeholder="weather"
                value={tool.name}
                onChange={(event) => setTool(index, { name: event.target.value.toLowerCase().replace(/[^a-z0-9_]/g, '_') })}
              />
              <Button
                type="button"
                size="icon-xs"
                variant="ghost"
                aria-label={xt('workflow_tools.agent_remove_tool')}
                onClick={() => set({ http_tools: config.http_tools.filter((_, at) => at !== index) })}
              >
                <XIcon aria-hidden="true" />
              </Button>
            </div>
            <Input
              aria-label={xt('workflow_tools.agent_tool_description')}
              placeholder={xt('workflow_tools.agent_tool_description')}
              value={tool.description}
              onChange={(event) => setTool(index, { description: event.target.value })}
            />
            <XeltoHttpStepFields
              embedded
              step={{ kind: 'http', http: tool }}
              onChange={({ http }) => setTool(index, http)}
            />
          </div>
        ))}
        {config.http_tools.length < MAX_HTTP_TOOLS && (
          <div>
            <Button
              type="button"
              size="xs"
              variant="ghost"
              onClick={() =>
                set({
                  http_tools: [
                    ...config.http_tools,
                    { name: '', description: '', method: 'POST', url: '', headers: [], body: '{"q": {{input_json}}}', extract: '' },
                  ],
                })
              }
            >
              <PlusIcon aria-hidden="true" />
              {xt('workflow_tools.agent_add_http_tool')}
            </Button>
          </div>
        )}
      </fieldset>
    </div>
  );
}

// ── the server-run panel: the user's MCP servers

export function XeltoMcpServers() {
  const xt = useXt();
  const { servers, refresh } = useMcpServers();
  const [draft, setDraft] = useState<McpServerEntry>({ id: '', name: '', url: '', headers: [] });
  const [checks, setChecks] = useState<Record<string, string>>({});
  const valid = SERVER_ID.test(draft.id) && draft.name.trim() && /^https?:\/\//.test(draft.url);
  const fail = (error: unknown) => toast.error(error instanceof ApiError ? error.detail : String(error));
  const save = async () => {
    try {
      await apiFetch(`/api/xelto/mcp-servers/${draft.id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: draft.name, url: draft.url, headers: draft.headers }),
      });
      setDraft({ id: '', name: '', url: '', headers: [] });
      await refresh();
    } catch (error) {
      fail(error);
    }
  };
  const remove = async (id: string) => {
    try {
      await apiFetch(`/api/xelto/mcp-servers/${id}`, { method: 'DELETE' });
      await refresh();
    } catch (error) {
      fail(error);
    }
  };
  const check = async (id: string) => {
    try {
      const { tools } = await apiJson<{ tools: McpToolEntry[] }>(`/api/xelto/mcp-servers/${id}/tools`);
      setChecks((current) => ({ ...current, [id]: xt('workflow_server.mcp_tools_count', { count: tools.length }) }));
    } catch (error) {
      const detail = error instanceof ApiError ? error.detail : String(error);
      const key = detail.startsWith('workflowRun.') ? `workflow_run.${detail.slice(12)}` : '';
      setChecks((current) => ({ ...current, [id]: key ? xt(key, { defaultValue: detail }) : detail }));
    }
  };
  const header = draft.headers[0] ?? { name: '', value: '' };
  return (
    <section className="grid gap-2" aria-label={xt('workflow_server.mcp_heading')}>
      <h3 className="text-sm font-medium">{xt('workflow_server.mcp_heading')}</h3>
      <p className="text-sm text-muted-foreground">{xt('workflow_server.mcp_description')}</p>
      {!servers.length && <p className="text-sm text-muted-foreground">{xt('workflow_server.no_mcp')}</p>}
      <ul className="grid gap-1">
        {servers.map((server) => (
          <li key={server.id} className="grid gap-0.5 text-sm">
            <div className="flex items-center justify-between gap-2">
              <span>
                {server.name} <code className="text-xs text-muted-foreground">{server.url}</code>
              </span>
              <span className="flex gap-1">
                <Button type="button" size="xs" variant="ghost" onClick={() => void check(server.id)}>
                  {xt('workflow_server.mcp_check')}
                </Button>
                <Button type="button" size="xs" variant="ghost" onClick={() => void remove(server.id)}>
                  {xt('workflow_server.mcp_remove')}
                </Button>
              </span>
            </div>
            {checks[server.id] && (
              <span role="status" className="text-xs text-muted-foreground">
                {checks[server.id]}
              </span>
            )}
          </li>
        ))}
      </ul>
      <div className="grid gap-2 sm:grid-cols-2">
        <Input
          aria-label={xt('workflow_server.mcp_id')}
          placeholder="knowledge"
          value={draft.id}
          onChange={(event) => setDraft({ ...draft, id: event.target.value.toLowerCase().replace(/[^a-z0-9_-]/g, '-') })}
        />
        <Input
          aria-label={xt('workflow_server.mcp_name')}
          placeholder={xt('workflow_server.mcp_name')}
          value={draft.name}
          onChange={(event) => setDraft({ ...draft, name: event.target.value })}
        />
        <Input
          className="sm:col-span-2"
          aria-label={xt('workflow_server.mcp_url')}
          placeholder="https://example.com/mcp"
          value={draft.url}
          onChange={(event) => setDraft({ ...draft, url: event.target.value })}
        />
        <Input
          aria-label={xt('workflow_http.header_name')}
          placeholder="Authorization"
          value={header.name}
          onChange={(event) =>
            setDraft({ ...draft, headers: event.target.value || header.value ? [{ ...header, name: event.target.value }] : [] })
          }
        />
        <Input
          aria-label={xt('workflow_http.header_value')}
          placeholder="Bearer {{secret.MCP_TOKEN}}"
          value={header.value}
          onChange={(event) =>
            setDraft({ ...draft, headers: event.target.value || header.name ? [{ ...header, value: event.target.value }] : [] })
          }
        />
      </div>
      <div>
        <Button type="button" size="sm" disabled={!valid} onClick={() => void save()}>
          {xt('workflow_server.mcp_save')}
        </Button>
      </div>
    </section>
  );
}
