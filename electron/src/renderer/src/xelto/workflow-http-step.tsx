// XELTO fork (G2.2): the "HTTP tool" workflow step. It runs only on the server
// (backend/xelto/workflows/outbound.py), where the operator's host list,
// address pinning and the user's encrypted secrets apply; the editor's own
// browser runtime refuses it like any step it cannot execute. Upstream files
// only reach this module through thin `XELTO:` hooks.
import { useEffect, useState } from 'react';
import { GlobeIcon, PlusIcon, XIcon } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Textarea } from '@/components/ui/textarea';
import { apiJson } from '@/lib/api/client';
import { useXt } from './i18n';
import { useXeltoUser } from './session';
import { XELTO_MEDIA_KINDS } from './workflow-media-steps';
import { XELTO_AI_KINDS } from './workflow-ai-steps';
import { useTypeNames } from './workflow-connection-rules';
import { STEP_TYPES } from './workflow-types';
import './workflows-fork.css'; // fork G5.2: the palette fits a short window

/** Kinds that exist only where server runs do (multi-user mode). */
const SERVER_ONLY: readonly string[] = ['http', 'mcp', ...XELTO_MEDIA_KINDS, ...XELTO_AI_KINDS];

export const HTTP_METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE'] as const;
export type XeltoHttpMethod = (typeof HTTP_METHODS)[number];
export interface XeltoHttpConfig {
  method: XeltoHttpMethod;
  url: string;
  headers: { name: string; value: string }[];
  body: string;
  extract: string;
}
export const MAX_HEADERS = 20;
const VARIABLES = ['input', 'input_json', 'item.name', 'secret.NAME'];
export const XeltoHttpIcon = GlobeIcon;

const HEADER_NAME = /^[!#$%&'*+.^_`|~0-9A-Za-z-]{1,100}$/;
const RESERVED = new Set(['host', 'content-length', 'transfer-encoding', 'connection']);
const EMPTY: XeltoHttpConfig = { method: 'POST', url: '', headers: [], body: '', extract: '' };

function text(value: unknown, max: number): string {
  return typeof value === 'string' ? value.slice(0, max) : '';
}

/** The step's saved settings, kept by the library parser (which drops unknown fields). */
export function xeltoParseStep(step: Record<string, unknown>): { http?: XeltoHttpConfig } {
  if (step.kind !== 'http') return {};
  const raw = (step.http && typeof step.http === 'object' ? step.http : {}) as Record<string, unknown>;
  const headers = Array.isArray(raw.headers) ? raw.headers : [];
  return {
    http: {
      method: HTTP_METHODS.includes(raw.method as XeltoHttpMethod)
        ? (raw.method as XeltoHttpMethod)
        : 'POST',
      url: text(raw.url, 4096),
      headers: headers.slice(0, MAX_HEADERS).flatMap((entry: unknown) => {
        const header = entry as Record<string, unknown> | null;
        return header && typeof header.name === 'string' && typeof header.value === 'string'
          ? [{ name: header.name.slice(0, 100), value: header.value.slice(0, 4096) }]
          : [];
      }),
      body: text(raw.body, 20_000),
      extract: text(raw.extract, 500),
    },
  };
}

/** Mirrors the server's `valid_http_config`, so the canvas flags what a run would refuse. */
export function xeltoHttpIssue(step: { http?: XeltoHttpConfig }): 'http' | null {
  const config = step.http;
  if (!config || !HTTP_METHODS.includes(config.method) || !config.url.trim()) return 'http';
  if (config.headers.length > MAX_HEADERS) return 'http';
  const bad = config.headers.some(
    (header) =>
      !HEADER_NAME.test(header.name) ||
      RESERVED.has(header.name.toLowerCase()) ||
      /[\r\n]/.test(header.value),
  );
  return bad ? 'http' : null;
}

export function xeltoHttpSummary(step: { http?: XeltoHttpConfig }): string {
  const config = step.http;
  if (!config) return '';
  let host = config.url;
  try {
    host = new URL(config.url.replace(/\{\{[^}]*\}\}/g, 'x')).host;
  } catch {
    // A URL still being typed: show it as written.
  }
  return `${config.method} ${host}`;
}

/** Palette filter: the tool steps exist only where server runs do (multi-user mode). */
export function useXeltoStepAvailable(): (kind: string) => boolean {
  const user = useXeltoUser();
  return (kind) => !SERVER_ONLY.includes(kind) || user !== null;
}

export function XeltoPaletteHint({ kind }: { kind: string }) {
  const xt = useXt();
  const user = useXeltoUser();
  const typeNames = useTypeNames();
  // Server-only kinds; the agent too once server runs exist (fork G2.3).
  const serverOnly = SERVER_ONLY.includes(kind) || (kind === 'agent' && user);
  // What the step takes and gives (fork G5.2), from the connection rules.
  const types = STEP_TYPES[kind as keyof typeof STEP_TYPES];
  const flow =
    types && types.accepts.length && types.output
      ? `${typeNames(types.accepts)} → ${types.output === 'same' ? xt('workflow_types.same') : typeNames([types.output])}`
      : null;
  return (
    <>
      {flow && <span className="opacity-70">{flow}</span>}
      {serverOnly && <span className="opacity-70">{xt('workflow_http.server_only')}</span>}
    </>
  );
}

export interface XeltoOutboundState {
  enabled: boolean;
  /** The "workflow_agent" LLM skill (fork G2.3). */
  agent?: { ready: boolean; reason: string | null };
}

/** The server's outbound policy and agent skill state; null while unknown. */
export function useXeltoOutbound(): XeltoOutboundState | null {
  const user = useXeltoUser();
  const [state, setState] = useState<XeltoOutboundState | null>(null);
  useEffect(() => {
    if (!user) return;
    let cancelled = false;
    apiJson<XeltoOutboundState>('/api/xelto/outbound').then(
      (next) => !cancelled && setState(next),
      () => !cancelled && setState(null),
    );
    return () => {
      cancelled = true;
    };
  }, [user]);
  return state;
}

/** Is any outbound call allowed on this server? null while unknown. */
export function useXeltoOutboundEnabled(): boolean | null {
  return useXeltoOutbound()?.enabled ?? null;
}

export function XeltoOutboundOff() {
  const xt = useXt();
  const enabled = useXeltoOutboundEnabled();
  if (enabled !== false) return null;
  return (
    <p role="status" className="text-xs text-muted-foreground">
      {xt('workflow_http.outbound_off')}
    </p>
  );
}

export function XeltoHttpStepFields({
  step,
  onChange,
  embedded = false,
}: {
  step: { kind: string; http?: XeltoHttpConfig };
  onChange(change: { http: XeltoHttpConfig }): void;
  /** Inside another step's settings (an agent's HTTP tool): no server-only notes. */
  embedded?: boolean;
}) {
  const xt = useXt();
  if (step.kind !== 'http') return null;
  const config = step.http ?? EMPTY;
  const set = (change: Partial<XeltoHttpConfig>) => onChange({ http: { ...config, ...change } });
  const setHeader = (index: number, change: Partial<{ name: string; value: string }>) =>
    set({
      headers: config.headers.map((header, at) => (at === index ? { ...header, ...change } : header)),
    });
  return (
    <div className="grid gap-2">
      {!embedded && (
        <>
          <p className="text-xs text-muted-foreground">{xt('workflow_http.server_only_note')}</p>
          <XeltoOutboundOff />
        </>
      )}
      <label className="grid gap-1 text-sm">
        {xt('workflow_http.method')}
        <select
          className="h-8 rounded-md border bg-transparent px-2 text-sm"
          value={config.method}
          onChange={(event) => set({ method: event.target.value as XeltoHttpMethod })}
        >
          {HTTP_METHODS.map((method) => (
            <option key={method} value={method}>
              {method}
            </option>
          ))}
        </select>
      </label>
      <label className="grid gap-1 text-sm">
        {xt('workflow_http.url')}
        <Input
          value={config.url}
          placeholder="https://api.example.com/v1/items?q={{input}}"
          onChange={(event) => set({ url: event.target.value })}
        />
      </label>
      <fieldset className="grid gap-1 text-sm">
        <legend>{xt('workflow_http.headers')}</legend>
        {config.headers.map((header, index) => (
          <div key={index} className="flex items-center gap-1">
            <Input
              aria-label={xt('workflow_http.header_name')}
              placeholder="Authorization"
              value={header.name}
              onChange={(event) => setHeader(index, { name: event.target.value })}
            />
            <Input
              aria-label={xt('workflow_http.header_value')}
              placeholder="Bearer {{secret.API_KEY}}"
              value={header.value}
              onChange={(event) => setHeader(index, { value: event.target.value })}
            />
            <Button
              type="button"
              size="icon-xs"
              variant="ghost"
              aria-label={xt('workflow_http.remove_header')}
              onClick={() => set({ headers: config.headers.filter((_, at) => at !== index) })}
            >
              <XIcon aria-hidden="true" />
            </Button>
          </div>
        ))}
        {config.headers.length < MAX_HEADERS && (
          <div>
            <Button
              type="button"
              size="xs"
              variant="ghost"
              onClick={() => set({ headers: [...config.headers, { name: '', value: '' }] })}
            >
              <PlusIcon aria-hidden="true" />
              {xt('workflow_http.add_header')}
            </Button>
          </div>
        )}
      </fieldset>
      {config.method !== 'GET' && (
        <label className="grid gap-1 text-sm">
          {xt('workflow_http.body')}
          <Textarea
            rows={4}
            value={config.body}
            placeholder={'{"text": {{input_json}}}'}
            onChange={(event) => set({ body: event.target.value })}
          />
        </label>
      )}
      <label className="grid gap-1 text-sm">
        {xt('workflow_http.extract')}
        <Input
          value={config.extract}
          placeholder="data.items[0].text"
          onChange={(event) => set({ extract: event.target.value })}
        />
        <span className="text-xs text-muted-foreground">{xt('workflow_http.extract_hint')}</span>
      </label>
      <p className="text-xs text-muted-foreground">
        {xt('workflow_http.variables')}{' '}
        {/* Literal template names, outside the translation (i18next would interpolate them). */}
        {VARIABLES.map((name) => (
          <code key={name} className="mr-1">{`{{${name}}}`}</code>
        ))}
      </p>
    </div>
  );
}
