// XELTO fork K4: types and queries of the engine catalog (backend/xelto/engine_catalog/router.py).
import { useQuery } from '@tanstack/react-query';
import { apiJson } from '@/lib/api/client';

export type CatalogKind = 'tts' | 'asr' | 'separation' | 'vc' | 'sfx' | 'music' | 'llm';
export const KIND_ORDER: readonly CatalogKind[] = [
  'tts',
  'asr',
  'separation',
  'vc',
  'sfx',
  'music',
  'llm',
];

export interface CatalogEngine {
  id: string;
  kind: CatalogKind;
  name: string;
  summary: { en: string; pl: string };
  homepage: string;
  license: { id: string; commercial: boolean; url: string; credit: string; notes: string };
  languages: string[];
  capabilities: {
    cloning: boolean;
    voice_design: boolean;
    emotion: boolean;
    instruct: string;
    streaming: boolean;
  };
  requirements: { cuda: 'required' | 'recommended' | 'none'; vram_gb: number; disk_gb: number };
  origin: 'shipped' | 'custom';
  runtime_type: 'sidecar' | 'openai-http' | 'ollama';
  runtime: { type: string; base_url?: string; model?: string };
  install: null | {
    installed: boolean;
    repair_available: boolean;
    managed: boolean;
    running: boolean;
    host_supported: boolean;
    host_reason: string | null;
  };
  licence: {
    repo_id: string;
    category: string | null;
    required: boolean;
    accepted: boolean;
    fingerprint: string | null;
  };
  weights_gb: number | null;
  /** Ollama models (kind llm, fork K5). */
  ollama: null | {
    model: string;
    pulled: boolean;
    job: null | {
      state: 'running' | 'done' | 'failed';
      status: string;
      percent: number | null;
      error: string | null;
    };
  };
}

export interface OllamaService {
  configured: boolean;
  reachable: boolean;
  version: string | null;
  models: string[];
}

export interface CatalogResponse {
  engines: CatalogEngine[];
  problems: { file: string; origin: string; message: string }[];
  host: { family: string; vram_gb: number | null; device_name: string | null };
  ollama: OllamaService | null;
}

export const CATALOG_KEY = ['xelto-engine-catalog'] as const;
export const CATALOG_URL = '/xelto/engine-catalog';

export function useEngineCatalog() {
  return useQuery({
    queryKey: CATALOG_KEY,
    queryFn: () => apiJson<CatalogResponse>(CATALOG_URL),
    refetchInterval: (query) =>
      query.state.data?.engines.some(
        (engine) => engine.install?.running || engine.ollama?.job?.state === 'running',
      )
        ? 3000
        : false,
  });
}

export interface CatalogFilters {
  polish: boolean;
  commercial: boolean;
  fits: boolean;
}

/** Whether *engine* runs on *host*: a CUDA-only engine needs CUDA, a GPU engine its VRAM. */
export function fitsHost(engine: CatalogEngine, host: CatalogResponse['host']) {
  const { cuda, vram_gb } = engine.requirements;
  if (cuda === 'required' && host.family !== 'cuda') return false;
  if (host.family === 'cuda' && cuda !== 'none' && host.vram_gb !== null && vram_gb > host.vram_gb)
    return false;
  return true;
}

export function matchesFilters(
  engine: CatalogEngine,
  filters: CatalogFilters,
  host: CatalogResponse['host'],
) {
  if (filters.polish && !engine.languages.includes('pl')) return false;
  if (filters.commercial && engine.licence.category !== 'commercial') return false;
  if (filters.fits && !fitsHost(engine, host)) return false;
  return true;
}
