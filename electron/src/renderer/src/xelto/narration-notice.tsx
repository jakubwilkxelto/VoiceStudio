// XELTO fork: edited narration times are information, not an error (fork plan B3).
//
// In narration mode the windows are meant to be adjusted by hand, but upstream
// announced every difference from the SRT in red as an alert, next to a button
// that undoes the edit. Here it reads as a neutral note and restoring stays an
// option.
import { useTranslation } from 'react-i18next';
import { InfoIcon } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useXt } from './i18n';

export function XeltoNarrationTimesNotice({
  disabled,
  onRestore,
}: {
  disabled?: boolean;
  onRestore: () => void;
}) {
  const { t } = useTranslation();
  const xt = useXt();
  return (
    <div role="status" className="flex items-center gap-2 text-xs text-muted-foreground">
      <InfoIcon aria-hidden="true" className="size-3.5 shrink-0" />
      <span className="min-w-0 flex-1">{xt('dub.narration_times_edited')}</span>
      <Button size="xs" variant="ghost" disabled={disabled} onClick={onRestore}>
        {t('dub.restore_srt_times')}
      </Button>
    </div>
  );
}
