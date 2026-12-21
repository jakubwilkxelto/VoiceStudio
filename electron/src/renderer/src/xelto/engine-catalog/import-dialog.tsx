// XELTO fork K4: import an engine manifest (YAML) written by the admin.
//
// The server validates it first (/validate) and the preview lists exactly what
// a later install would put on the server: packages from PyPI and the pinned
// Hugging Face weights. Saving needs an explicit confirmation.
import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Textarea } from '@/components/ui/textarea';
import { apiJson, describeError } from '@/lib/api/client';
import { queryKeys } from '@/lib/query';
import { useXt } from '../i18n';
import { CATALOG_KEY, CATALOG_URL } from './catalog-api';

interface Preview {
  manifest: {
    id: string;
    name: string;
    kind: string;
    license: { id: string; commercial: boolean };
    runtime: {
      type: string;
      packages?: string[];
      weights?: { repo: string; revision: string } | null;
      base_url?: string;
      model?: string;
    };
  };
  replaces: boolean;
  conflict: boolean;
}

const MAX_BYTES = 64 * 1024;

/** A starting point for a TTS server on the private network (runtime: openai-http). */
export const HTTP_TEMPLATE = `schema: 1
id: my-tts-server
kind: tts
name: My TTS server
summary:
  en: Speech from an OpenAI-compatible server on our network.
  pl: Mowa z serwera zgodnego z OpenAI w naszej sieci.
homepage: https://docs.vllm.ai/projects/vllm-omni/
license:
  id: Apache-2.0
  commercial: true
  url: https://example.org/licence
languages: [en]
runtime:
  type: openai-http
  base_url: http://tts-server:8000/v1
  model: tts-model
  voice: default
  sample_rate: 24000
`;

export function CatalogImportDialog() {
  const { t } = useTranslation();
  const xt = useXt();
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState('');
  const [preview, setPreview] = useState<Preview | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const reset = (next = '') => {
    setText(next);
    setPreview(null);
    setConfirmed(false);
    setError(null);
  };
  const readFile = async (file: File | undefined) => {
    if (!file) return;
    if (file.size > MAX_BYTES) return setError(xt('engine_catalog.import_too_large'));
    reset(await file.text());
  };
  const call = async <T,>(path: string): Promise<T | null> => {
    setBusy(true);
    setError(null);
    try {
      return await apiJson<T>(path, { method: 'POST', body: JSON.stringify({ manifest: text }) });
    } catch (cause) {
      setError(describeError(cause));
      return null;
    } finally {
      setBusy(false);
    }
  };
  const validate = async () => setPreview(await call<Preview>(`${CATALOG_URL}/validate`));
  const save = async () => {
    if (!(await call(`${CATALOG_URL}/manifests`))) return;
    await client.invalidateQueries({ queryKey: CATALOG_KEY });
    await client.invalidateQueries({ queryKey: queryKeys.engines });
    setOpen(false);
    reset();
  };
  const runtime = preview?.manifest.runtime;

  return (
    <>
      <Button variant="outline" size="sm" onClick={() => (reset(), setOpen(true))}>
        {xt('engine_catalog.import')}
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>{xt('engine_catalog.import_title')}</DialogTitle>
            <DialogDescription>{xt('engine_catalog.import_body')}</DialogDescription>
          </DialogHeader>
          <div className="flex flex-wrap items-center gap-3">
            <Button size="sm" variant="outline" onClick={() => reset(HTTP_TEMPLATE)}>
              {xt('engine_catalog.template_http')}
            </Button>
          </div>
          <input
            type="file"
            accept=".yaml,.yml,text/yaml"
            aria-label={xt('engine_catalog.import_file')}
            onChange={(event) => void readFile(event.target.files?.[0])}
            className="text-sm"
          />
          <Textarea
            value={text}
            onChange={(event) => reset(event.target.value)}
            rows={10}
            spellCheck={false}
            aria-label={xt('engine_catalog.import_text')}
            className="font-mono text-xs"
          />
          {preview && runtime && (
            <div className="rounded-md border p-3 text-sm">
              <p className="font-medium">
                {preview.manifest.name}{' '}
                <span className="text-muted-foreground">({preview.manifest.id})</span>
              </p>
              {runtime.packages && (
                <p>
                  {xt('engine_catalog.import_packages')}: <code>{runtime.packages.join(', ')}</code>
                </p>
              )}
              {runtime.weights && (
                <p>
                  {xt('engine_catalog.import_weights')}: <code>{runtime.weights.repo}</code>
                </p>
              )}
              {runtime.base_url && (
                <p>
                  {xt('engine_catalog.import_endpoint')}: <code>{runtime.base_url}</code>
                </p>
              )}
              <p>
                {xt('engine_catalog.licence')}: {preview.manifest.license.id}
              </p>
              {preview.replaces && (
                <p className="text-amber-600">{xt('engine_catalog.import_replaces')}</p>
              )}
              {preview.conflict && (
                <p className="text-destructive">{xt('engine_catalog.import_conflict')}</p>
              )}
              {!preview.conflict && (
                <label className="mt-2 flex items-start gap-2">
                  <input
                    type="checkbox"
                    className="mt-0.5"
                    checked={confirmed}
                    onChange={(event) => setConfirmed(event.target.checked)}
                  />
                  <span>{xt('engine_catalog.import_confirm')}</span>
                </label>
              )}
            </div>
          )}
          {error && <p className="whitespace-pre-wrap text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>{t('common.cancel')}</DialogClose>
            {preview ? (
              <Button disabled={busy || !confirmed || preview.conflict} onClick={() => void save()}>
                {xt('engine_catalog.import_save')}
              </Button>
            ) : (
              <Button disabled={busy || !text.trim()} onClick={() => void validate()}>
                {xt('engine_catalog.import_check')}
              </Button>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
