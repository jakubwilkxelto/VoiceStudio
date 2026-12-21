// XELTO fork K5: a catalog language model in the server's Ollama service.
//
// Download and remove go through the catalog routes (admin only); "Use as the
// app's LLM" saves the model on upstream's own Ollama provider and makes it
// active, so translation, workflows and the agent use it.
import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Trash2Icon } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { apiJson, describeError } from '@/lib/api/client';
import { useXt } from '../i18n';
import { CATALOG_KEY, CATALOG_URL, type CatalogEngine, type OllamaService } from './catalog-api';

export function OllamaActions({
  engine,
  service,
}: {
  engine: CatalogEngine;
  service: OllamaService | null;
}) {
  const xt = useXt();
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [used, setUsed] = useState(false);
  const model = engine.ollama;
  if (!service?.configured)
    return <p className="text-xs text-muted-foreground">{xt('engine_catalog.ollama_off')}</p>;
  if (!service.reachable)
    return <p className="text-xs text-destructive">{xt('engine_catalog.ollama_down')}</p>;
  if (!model) return null;
  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await action();
      await client.invalidateQueries({ queryKey: CATALOG_KEY });
    } catch (cause) {
      setError(describeError(cause));
    } finally {
      setBusy(false);
    }
  };
  const path = `${CATALOG_URL}/ollama/${encodeURIComponent(engine.id)}`;
  const pull = () => run(() => apiJson(`${path}/pull`, { method: 'POST' }));
  const remove = () => run(() => apiJson(path, { method: 'DELETE' }));
  const use = () =>
    run(async () => {
      await apiJson('/api/settings/llm-providers/ollama', {
        method: 'PUT',
        body: JSON.stringify({ model: model.model, make_active: true }),
      });
      await client.invalidateQueries({ queryKey: ['llm-providers'] });
      await client.invalidateQueries({ queryKey: ['llm-skills'] });
      setUsed(true);
    });
  const job = model.job;
  const running = job?.state === 'running';
  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center gap-2">
        {running ? (
          <span className="text-sm text-muted-foreground">
            {xt('engine_catalog.downloading', { percent: job.percent ?? 0 })}
          </span>
        ) : model.pulled ? (
          <>
            <Badge>{xt('engine_catalog.downloaded')}</Badge>
            <Button size="sm" disabled={busy} onClick={() => void use()}>
              {xt('engine_catalog.use_llm')}
            </Button>
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => void remove()}>
              <Trash2Icon className="size-3.5" />
              {xt('engine_catalog.remove_model')}
            </Button>
          </>
        ) : (
          <Button size="sm" disabled={busy} onClick={() => void pull()}>
            {xt('engine_catalog.download', { gb: engine.requirements.disk_gb })}
          </Button>
        )}
      </div>
      {used && <p className="text-xs text-muted-foreground">{xt('engine_catalog.llm_active')}</p>}
      {job?.state === 'failed' && job.error && (
        <p className="text-xs text-destructive">{job.error}</p>
      )}
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  );
}
