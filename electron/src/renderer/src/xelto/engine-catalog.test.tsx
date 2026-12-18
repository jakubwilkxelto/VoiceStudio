import '@/i18n';
import i18next from 'i18next';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { XELTO_LOCALES, XELTO_NS } from './i18n';
import type { CatalogEngine, CatalogResponse } from './engine-catalog/catalog-api';

const mocks = vi.hoisted(() => ({ apiJson: vi.fn() }));
vi.mock('@/lib/api/client', () => ({
  apiJson: mocks.apiJson,
  describeError: (error: unknown) => String(error),
}));
vi.mock('@/features/settings/engine-install', () => ({
  EngineInstall: ({ id }: { id: string }) => <button type="button">install {id}</button>,
}));

import { fitsHost, matchesFilters } from './engine-catalog/catalog-api';
import { XeltoEngineCatalogSettings } from './engine-catalog/engine-catalog-page';
import { XELTO_SETTINGS_PAGES } from './engine-catalog/settings-entry';
import { visibleToUser } from './admin-visibility';

beforeAll(async () => {
  await i18next.changeLanguage('en');
  i18next.addResourceBundle('en', XELTO_NS, XELTO_LOCALES.en, true, true);
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const engine = (extra: Partial<CatalogEngine>): CatalogEngine => ({
  id: 'chatterbox-multilingual',
  kind: 'tts',
  name: 'Chatterbox Multilingual',
  summary: { en: 'Expressive cloning.', pl: 'Ekspresyjne klonowanie.' },
  homepage: 'https://example.org',
  license: { id: 'MIT', commercial: true, url: 'https://example.org/l', credit: '', notes: '' },
  languages: ['en', 'pl'],
  capabilities: {
    cloning: true,
    voice_design: false,
    emotion: false,
    instruct: 'none',
    streaming: false,
  },
  requirements: { cuda: 'recommended', vram_gb: 6, disk_gb: 12 },
  origin: 'shipped',
  runtime_type: 'sidecar',
  runtime: { type: 'sidecar' },
  install: {
    installed: false,
    repair_available: false,
    managed: false,
    running: false,
    host_supported: true,
    host_reason: null,
  },
  licence: {
    repo_id: 'r/c',
    category: 'commercial',
    required: false,
    accepted: true,
    fingerprint: null,
  },
  weights_gb: 3.3,
  ollama: null,
  ...extra,
});

const NC = engine({
  id: 'xtts-v2',
  name: 'XTTS-v2',
  languages: ['pl', 'cs'],
  license: { id: 'CPML', commercial: false, url: 'https://example.org/c', credit: '', notes: '' },
  requirements: { cuda: 'required', vram_gb: 30, disk_gb: 8 },
  licence: {
    repo_id: 'c/x',
    category: 'noncommercial',
    required: true,
    accepted: false,
    fingerprint: 'v2:x',
  },
  origin: 'custom',
});
const GERMAN = engine({ id: 'de-only', name: 'German only', languages: ['de'] });
const HOST: CatalogResponse['host'] = { family: 'cuda', vram_gb: 24, device_name: 'RTX 4090' };

function renderPage(response: CatalogResponse) {
  mocks.apiJson.mockImplementation(async (path: string) => {
    if (path === '/xelto/engine-catalog') return response;
    if (path === '/xelto/engine-catalog/validate')
      return {
        manifest: {
          id: 'new-engine',
          name: 'New engine',
          kind: 'tts',
          license: { id: 'MIT', commercial: true },
          runtime: {
            type: 'sidecar',
            packages: ['example==1.0'],
            weights: { repo: 'o/n', revision: 'a' },
          },
        },
        replaces: false,
        conflict: false,
      };
    return {};
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <XeltoEngineCatalogSettings />
    </QueryClientProvider>,
  );
}

describe('K4: engine catalog filters', () => {
  it('judge GPU fit from the engine requirements', () => {
    expect(fitsHost(engine({}), HOST)).toBe(true);
    expect(fitsHost(NC, HOST)).toBe(false); // 30 GB on a 24 GB card
    expect(fitsHost(NC, { family: 'cpu', vram_gb: null, device_name: null })).toBe(false);
    expect(fitsHost(engine({}), { family: 'cpu', vram_gb: null, device_name: null })).toBe(true);
  });

  it('combine Polish, commercial use and fit', () => {
    const all = { polish: true, commercial: true, fits: true };
    expect(matchesFilters(engine({}), all, HOST)).toBe(true);
    expect(matchesFilters(NC, { polish: true, commercial: false, fits: false }, HOST)).toBe(true);
    expect(matchesFilters(NC, { polish: false, commercial: true, fits: false }, HOST)).toBe(false);
    expect(matchesFilters(GERMAN, { polish: true, commercial: false, fits: false }, HOST)).toBe(
      false,
    );
  });
});

describe('K4: engine catalog page', () => {
  it('lists engines by kind with install, licence and imported-manifest actions', async () => {
    renderPage({ engines: [engine({}), NC], problems: [], host: HOST, ollama: null });
    expect(await screen.findByText('Chatterbox Multilingual')).toBeTruthy();
    expect(screen.getByText('Text to speech')).toBeTruthy();
    expect(screen.getByText('install chatterbox-multilingual')).toBeTruthy();
    expect(screen.getByText('Review licence')).toBeTruthy();
    expect(screen.getByText('Remove manifest')).toBeTruthy();
    expect(screen.getByText('This server: RTX 4090, 24 GB of GPU memory.')).toBeTruthy();
  });

  it('filters to Polish-speaking engines', async () => {
    renderPage({ engines: [engine({}), GERMAN], problems: [], host: HOST, ollama: null });
    await screen.findByText('German only');
    fireEvent.click(screen.getByRole('switch', { name: 'Speaks Polish' }));
    await waitFor(() => expect(screen.queryByText('German only')).toBeNull());
    expect(screen.getByText('Chatterbox Multilingual')).toBeTruthy();
  });

  it('reports skipped manifests', async () => {
    renderPage({
      engines: [],
      problems: [{ file: 'broken.yaml', origin: 'custom', message: 'not valid YAML' }],
      host: HOST,
      ollama: null,
    });
    expect(await screen.findByText('broken.yaml')).toBeTruthy();
    expect(screen.getByText(/not valid YAML/)).toBeTruthy();
  });

  it('imports a manifest only after a preview and an explicit confirmation', async () => {
    renderPage({ engines: [engine({})], problems: [], host: HOST, ollama: null });
    fireEvent.click(await screen.findByText('Import manifest'));
    fireEvent.change(screen.getByLabelText('Manifest text'), {
      target: { value: 'id: new-engine' },
    });
    fireEvent.click(screen.getByText('Check'));
    expect(await screen.findByText('example==1.0')).toBeTruthy();
    const save = screen.getByRole('button', { name: 'Import' });
    expect(save.hasAttribute('disabled')).toBe(true);
    fireEvent.click(screen.getByLabelText(/I trust these packages/));
    fireEvent.click(save);
    await waitFor(() =>
      expect(mocks.apiJson).toHaveBeenCalledWith(
        '/xelto/engine-catalog/manifests',
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({ manifest: 'id: new-engine' }),
        }),
      ),
    );
  });
});

const BIELIK = engine({
  id: 'bielik-11b-v3',
  kind: 'llm',
  name: 'Bielik 11B v3',
  runtime_type: 'ollama',
  install: null,
  requirements: { cuda: 'recommended', vram_gb: 9, disk_gb: 7 },
  ollama: { model: 'SpeakLeash/bielik:Q4', pulled: false, job: null },
});
const SERVICE = { configured: true, reachable: true, version: '0.40.24', models: [] };

describe('K5: language models in Ollama', () => {
  it('downloads a model the catalog lists', async () => {
    renderPage({ engines: [BIELIK], problems: [], host: HOST, ollama: SERVICE });
    expect(await screen.findByText('Language models (LLM)')).toBeTruthy();
    fireEvent.click(screen.getByText('Download (7 GB)'));
    await waitFor(() =>
      expect(mocks.apiJson).toHaveBeenCalledWith(
        '/xelto/engine-catalog/ollama/bielik-11b-v3/pull',
        {
          method: 'POST',
        },
      ),
    );
  });

  it('sets a downloaded model as the app LLM through the Ollama provider', async () => {
    const pulled = {
      ...BIELIK,
      ollama: { model: 'SpeakLeash/bielik:Q4', pulled: true, job: null },
    };
    renderPage({ engines: [pulled], problems: [], host: HOST, ollama: SERVICE });
    fireEvent.click(await screen.findByText("Use as the app's LLM"));
    await waitFor(() =>
      expect(mocks.apiJson).toHaveBeenCalledWith('/api/settings/llm-providers/ollama', {
        method: 'PUT',
        body: JSON.stringify({ model: 'SpeakLeash/bielik:Q4', make_active: true }),
      }),
    );
    expect(await screen.findByText(/translation, workflows and the agent/)).toBeTruthy();
  });

  it('says when the server has no Ollama', async () => {
    renderPage({
      engines: [BIELIK],
      problems: [],
      host: HOST,
      ollama: { ...SERVICE, configured: false },
    });
    expect(await screen.findByText(/Ollama is not configured/)).toBeTruthy();
    expect(screen.queryByText('Download (7 GB)')).toBeNull();
  });

  it('labels own terms apart from non-commercial licences', async () => {
    const gemma = engine({
      id: 'gemma',
      name: 'Gemma',
      license: { id: 'Gemma', commercial: true, url: 'https://e.org', credit: '', notes: '' },
      licence: {
        repo_id: 'x/g',
        category: 'unknown',
        required: true,
        accepted: false,
        fingerprint: 'v2:a',
      },
    });
    renderPage({ engines: [gemma, NC], problems: [], host: HOST, ollama: null });
    expect(await screen.findByText('Gemma · terms apply')).toBeTruthy();
    expect(screen.getByText('CPML · non-commercial')).toBeTruthy();
  });
});

describe('K4: Settings entry', () => {
  it('is an admin page labelled in the default namespace', () => {
    const [page] = XELTO_SETTINGS_PAGES;
    expect(visibleToUser(page.to)).toBe(false);
    expect(i18next.t(page.label)).toBe('Engine catalog');
  });
});
