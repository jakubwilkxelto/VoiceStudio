// XELTO fork K4: accept a catalog engine's licence terms (upstream's acceptance store).
//
// A non-commercial or research-only model stays unusable until the admin
// confirms the rights its licence requires (services/model_acceptance.py); the
// acceptance is bound to the terms' fingerprint, so changed terms ask again.
import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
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
import { apiJson, describeError } from '@/lib/api/client';
import { queryKeys } from '@/lib/query';
import { useXt } from '../i18n';
import { CATALOG_KEY, type CatalogEngine } from './catalog-api';

interface LicenceDetails {
  info: {
    license?: string | null;
    notes?: string | null;
    source_url?: string | null;
    credit?: string | null;
  };
  acceptance: { fingerprint: string };
}

export function CatalogLicenceDialog({ engine }: { engine: CatalogEngine }) {
  const { t } = useTranslation();
  const xt = useXt();
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const repo = engine.licence.repo_id;
  const details = useQuery({
    queryKey: ['xelto-catalog-licence', repo],
    queryFn: () => apiJson<LicenceDetails>(`/models/licenses/details/${repo}`),
    enabled: open,
  });
  const accept = async () => {
    const fingerprint = details.data?.acceptance.fingerprint;
    if (!fingerprint || busy) return;
    setBusy(true);
    setError(null);
    try {
      await apiJson('/models/licenses/accept', {
        method: 'POST',
        body: JSON.stringify({ repo_id: repo, fingerprint }),
      });
      await client.invalidateQueries({ queryKey: CATALOG_KEY });
      await client.invalidateQueries({ queryKey: queryKeys.engines });
      setOpen(false);
    } catch (cause) {
      setError(describeError(cause));
    } finally {
      setBusy(false);
    }
  };
  const info = details.data?.info;
  return (
    <>
      <Button size="sm" variant="outline" onClick={() => (setConfirmed(false), setOpen(true))}>
        {xt('engine_catalog.licence_review')}
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{xt('engine_catalog.licence_title', { name: engine.name })}</DialogTitle>
            <DialogDescription>{xt('engine_catalog.licence_body')}</DialogDescription>
          </DialogHeader>
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
            <dt className="text-muted-foreground">{xt('engine_catalog.licence')}</dt>
            <dd>{info?.license ?? engine.license.id}</dd>
            {info?.notes && (
              <>
                <dt className="text-muted-foreground">{xt('engine_catalog.notes')}</dt>
                <dd>{info.notes}</dd>
              </>
            )}
            <dt className="text-muted-foreground">{xt('engine_catalog.source')}</dt>
            <dd className="break-all">
              <a
                href={info?.source_url ?? engine.license.url}
                target="_blank"
                rel="noreferrer"
                className="underline"
              >
                {info?.source_url ?? engine.license.url}
              </a>
            </dd>
          </dl>
          <label className="flex items-start gap-2 text-sm">
            <input
              type="checkbox"
              className="mt-0.5"
              checked={confirmed}
              onChange={(event) => setConfirmed(event.target.checked)}
            />
            <span>{xt('engine_catalog.licence_confirm')}</span>
          </label>
          {error && <p className="text-sm text-destructive">{error}</p>}
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>{t('common.cancel')}</DialogClose>
            <Button disabled={!confirmed || busy || !details.data} onClick={() => void accept()}>
              {xt('engine_catalog.licence_accept')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
