// XELTO fork K4: Settings → Engine catalog (plan docs/fork/plans/engine-catalog.md).
//
// Engines described by manifests (backend/xelto/engine_catalog/), with what an
// admin needs to choose one: languages, licence, GPU memory and disk. Install,
// repair and delete use upstream's EngineInstall, because a catalog engine is
// registered into the installer like any built-in sidecar engine; once
// installed it appears in Settings → Models and in the engine pickers.
import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { ExternalLinkIcon, Trash2Icon } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Switch } from '@/components/ui/switch';
import { EngineInstall } from '@/features/settings/engine-install';
import { apiJson, describeError } from '@/lib/api/client';
import { queryKeys } from '@/lib/query';
import { useXt } from '../i18n';
import {
  CATALOG_KEY,
  CATALOG_URL,
  KIND_ORDER,
  fitsHost,
  matchesFilters,
  useEngineCatalog,
  type CatalogEngine,
  type CatalogFilters,
  type CatalogResponse,
} from './catalog-api';
import { CatalogImportDialog } from './import-dialog';
import { CatalogLicenceDialog } from './licence-dialog';
import { OllamaActions } from './ollama-actions';

function LicenceBadge({ engine }: { engine: CatalogEngine }) {
  const xt = useXt();
  const category = engine.licence.category;
  // Non-commercial is said as such; unknown or conditional terms are not.
  const note =
    category === 'noncommercial'
      ? xt('engine_catalog.non_commercial')
      : category !== 'commercial'
        ? xt('engine_catalog.licence_terms')
        : null;
  return (
    <Badge variant={note ? 'destructive' : 'secondary'} title={engine.license.notes || undefined}>
      {engine.license.id}
      {note && ` · ${note}`}
    </Badge>
  );
}

function RemoveManifest({ engine }: { engine: CatalogEngine }) {
  const xt = useXt();
  const client = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const remove = async () => {
    setError(null);
    try {
      await apiJson(`${CATALOG_URL}/manifests/${encodeURIComponent(engine.id)}`, {
        method: 'DELETE',
      });
      await client.invalidateQueries({ queryKey: CATALOG_KEY });
      await client.invalidateQueries({ queryKey: queryKeys.engines });
    } catch (cause) {
      setError(describeError(cause));
    }
  };
  return (
    <span className="flex items-center gap-2">
      <Button size="sm" variant="ghost" onClick={() => void remove()}>
        <Trash2Icon className="size-3.5" />
        {xt('engine_catalog.remove_manifest')}
      </Button>
      {error && <span className="text-xs text-destructive">{error}</span>}
    </span>
  );
}

function EngineCard({
  engine,
  host,
  ollama,
}: {
  engine: CatalogEngine;
  host: CatalogResponse['host'];
  ollama: CatalogResponse['ollama'];
}) {
  const xt = useXt();
  const { i18n } = useTranslation();
  const summary = i18n.language.startsWith('pl') ? engine.summary.pl : engine.summary.en;
  const install = engine.install;
  const fits = fitsHost(engine, host);
  const needsLicence = engine.licence.required && !engine.licence.accepted;
  const caps = engine.capabilities;
  return (
    <article
      className="flex flex-col gap-2 rounded-lg border bg-card p-4"
      data-testid={`catalog-${engine.id}`}
    >
      <header className="flex flex-wrap items-center gap-2">
        <h3 className="text-sm font-semibold">{engine.name}</h3>
        <LicenceBadge engine={engine} />
        {engine.origin === 'custom' && (
          <Badge variant="outline">{xt('engine_catalog.imported')}</Badge>
        )}
        {install?.installed && <Badge>{xt('engine_catalog.installed')}</Badge>}
        {install && !install.installed && install.managed && !install.running && (
          <Badge variant="outline">{xt('engine_catalog.update_needed')}</Badge>
        )}
        <a
          href={engine.homepage}
          target="_blank"
          rel="noreferrer"
          className="ml-auto text-muted-foreground hover:text-foreground"
          aria-label={xt('engine_catalog.homepage')}
        >
          <ExternalLinkIcon className="size-4" />
        </a>
      </header>
      <p className="text-sm text-muted-foreground">{summary}</p>
      <div className="flex flex-wrap gap-1.5 text-xs">
        <Badge variant="outline">
          {xt('engine_catalog.languages', { n: engine.languages.length })}
          {engine.languages.includes('pl') && ' · PL'}
        </Badge>
        {caps.cloning && <Badge variant="outline">{xt('engine_catalog.cap_cloning')}</Badge>}
        {caps.voice_design && <Badge variant="outline">{xt('engine_catalog.cap_design')}</Badge>}
        {caps.emotion && <Badge variant="outline">{xt('engine_catalog.cap_emotion')}</Badge>}
        {engine.requirements.vram_gb > 0 && (
          <Badge variant={fits ? 'outline' : 'destructive'}>
            {xt('engine_catalog.vram', { gb: engine.requirements.vram_gb })}
          </Badge>
        )}
        <Badge variant="outline">
          {xt('engine_catalog.disk', { gb: engine.requirements.disk_gb })}
        </Badge>
      </div>
      {install && !install.host_supported && install.host_reason && (
        <p className="text-xs text-destructive">{install.host_reason}</p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {engine.runtime_type === 'sidecar' && <EngineInstall id={engine.id} name={engine.name} />}
        {engine.runtime_type === 'ollama' && <OllamaActions engine={engine} service={ollama} />}
        {engine.runtime_type === 'openai-http' && (
          <span className="text-xs text-muted-foreground">
            {xt('engine_catalog.import_endpoint')}: <code>{engine.runtime.base_url}</code>
          </span>
        )}
        {needsLicence && <CatalogLicenceDialog engine={engine} />}
        {engine.origin === 'custom' && !install?.managed && <RemoveManifest engine={engine} />}
      </div>
      {needsLicence && (
        <p className="text-xs text-muted-foreground">{xt('engine_catalog.licence_needed')}</p>
      )}
    </article>
  );
}

function FilterSwitch({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (value: boolean) => void;
}) {
  return (
    <label className="flex items-center gap-2 text-sm">
      <Switch checked={checked} onCheckedChange={(value) => onChange(Boolean(value))} />
      {label}
    </label>
  );
}

export function XeltoEngineCatalogSettings() {
  const xt = useXt();
  const catalog = useEngineCatalog();
  const [filters, setFilters] = useState<CatalogFilters>({
    polish: false,
    commercial: false,
    fits: false,
  });
  const set = (key: keyof CatalogFilters) => (value: boolean) =>
    setFilters((f) => ({ ...f, [key]: value }));
  if (catalog.isLoading)
    return <p className="text-sm text-muted-foreground">{xt('engine_catalog.loading')}</p>;
  if (catalog.error || !catalog.data)
    return <p className="text-sm text-destructive">{describeError(catalog.error)}</p>;
  const { engines, problems, host, ollama } = catalog.data;
  const shown = engines.filter((engine) => matchesFilters(engine, filters, host));
  return (
    <div className="flex max-w-4xl flex-col gap-4">
      <p className="text-sm text-muted-foreground">{xt('engine_catalog.intro')}</p>
      <p className="text-xs text-muted-foreground">
        {host.device_name
          ? xt('engine_catalog.host_gpu', { name: host.device_name, gb: host.vram_gb ?? '?' })
          : xt('engine_catalog.host_cpu')}
      </p>
      <div className="flex flex-wrap items-center gap-4">
        <FilterSwitch
          label={xt('engine_catalog.filter_polish')}
          checked={filters.polish}
          onChange={set('polish')}
        />
        <FilterSwitch
          label={xt('engine_catalog.filter_commercial')}
          checked={filters.commercial}
          onChange={set('commercial')}
        />
        <FilterSwitch
          label={xt('engine_catalog.filter_fits')}
          checked={filters.fits}
          onChange={set('fits')}
        />
        <span className="ml-auto">
          <CatalogImportDialog />
        </span>
      </div>
      {problems.length > 0 && (
        <div role="alert" className="rounded-md border border-destructive/40 p-3 text-sm">
          <p className="font-medium">{xt('engine_catalog.problems')}</p>
          <ul className="mt-1 list-disc pl-5">
            {problems.map((problem) => (
              <li key={`${problem.origin}/${problem.file}`}>
                <code>{problem.file}</code>: {problem.message}
              </li>
            ))}
          </ul>
        </div>
      )}
      {shown.length === 0 && (
        <p className="text-sm text-muted-foreground">{xt('engine_catalog.empty')}</p>
      )}
      {KIND_ORDER.map((kind) => {
        const group = shown.filter((engine) => engine.kind === kind);
        if (group.length === 0) return null;
        return (
          <section key={kind} className="flex flex-col gap-2">
            <h2 className="text-sm font-semibold">{xt(`engine_catalog.kind_${kind}`)}</h2>
            {group.map((engine) => (
              <EngineCard key={engine.id} engine={engine} host={host} ollama={ollama} />
            ))}
          </section>
        );
      })}
    </div>
  );
}
