// XELTO fork: the detected spoken language, its warning and a way to change it (fork plan A4).
//
// Upstream showed a bare "Auto" after preparation, even when detection picked
// the wrong language, and the choice could not be changed. The detected
// language is `session.sourceLang`; the low-confidence warning comes from the
// transcription's `final` event (`source_lang_warning`, backend
// `xelto/dub_language.py`). A changed language reaches the job with the next
// translation (`remember_source_language`), so existing translations, made
// from the wrong language, are cleared first.
import { useState } from 'react';
import { useStore } from '@tanstack/react-store';
import { useTranslation } from 'react-i18next';
import { TriangleAlertIcon } from 'lucide-react';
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
import { LanguagePicker } from '@/features/clone/language-picker';
import {
  clearDubEditHistory,
  dubSession,
  setDubProduction,
  type DubSegment,
  type DubSession,
} from '@/features/dub/dub-session';
import { dubSourceLanguage } from '@/features/dub/source-language';
import { LANG_CODES } from '@shared/utils/languages';
import { useXt } from './i18n';
import { noteXeltoSourceWarning, xeltoSourceWarnings } from './source-warning';

type Xt = ReturnType<typeof useXt>;

function labelOf(code: string | undefined): string | undefined {
  if (!code) return undefined;
  return LANG_CODES.find((item) => item.code === code)?.label || code;
}

/** "Polish", or "Auto (detected: Polish)" when the user left it on Auto. */
export function xeltoSpokenLabel(
  session: Pick<DubSession, 'sourceLanguage' | 'sourceLang'>,
  auto: string,
  xt: Xt,
): string {
  const chosen = labelOf(session.sourceLanguage);
  if (chosen) return chosen;
  const detected = labelOf(dubSourceLanguage(undefined, session.sourceLang));
  return detected ? xt('dub.auto_detected', { language: detected }) : auto;
}

function translated(segment: DubSegment): boolean {
  return Object.values(segment.translations || {}).some((text) => Boolean(text?.trim()));
}

export function xeltoHasTranslations(segments: DubSegment[]): boolean {
  return segments.some(translated);
}

function untranslate(segment: DubSegment): DubSegment {
  if (!translated(segment) && !segment.translate_errors && !segment.translate_error) return segment;
  return {
    ...segment,
    text: segment.text_original ?? segment.text,
    translations: undefined,
    translate_errors: undefined,
    translate_error: undefined,
  };
}

/** Drop every translation (subtitles and narration blocks); the source text stays. */
export function clearXeltoTranslations(): void {
  clearDubEditHistory();
  dubSession.setState((current) => ({
    ...current,
    segments: current.segments.map(untranslate),
    ...(current.narration
      ? {
          narration: {
            ...current.narration,
            captions: current.narration.captions.map(untranslate),
            blocks: current.narration.blocks.map(untranslate),
          },
        }
      : {}),
  }));
}

export function XeltoSourceLanguageChange({ session, locked }: { session: DubSession; locked: boolean }) {
  const { t } = useTranslation();
  const xt = useXt();
  const warned = useStore(xeltoSourceWarnings, (state) => Boolean(session.jobId && state[session.jobId]));
  const [editing, setEditing] = useState(false);
  const [pending, setPending] = useState<string | undefined>();
  if (!session.jobId) return null;
  const auto = t('dub.num_speakers_auto');
  const apply = (code: string | undefined) => {
    if (xeltoHasTranslations(session.segments)) clearXeltoTranslations();
    setDubProduction({ sourceLanguage: code });
    if (code) noteXeltoSourceWarning(session.jobId, false);
    setPending(undefined);
    setEditing(false);
  };
  const choose = (label: string) => {
    const code = LANG_CODES.find((item) => item.label === label)?.code;
    if (code === session.sourceLanguage) return setEditing(false);
    if (xeltoHasTranslations(session.segments)) setPending(code ?? '');
    else apply(code);
  };
  return (
    <div data-slot="xelto-source-language" className="space-y-1.5 text-xs">
      {warned && !session.sourceLanguage && (
        <p role="status" className="flex items-start gap-1.5 text-amber-700 dark:text-amber-400">
          <TriangleAlertIcon aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
          {xt('dub.detection_uncertain')}
        </p>
      )}
      {editing ? (
        <LanguagePicker
          ariaLabel={t('dub.source_language')}
          value={labelOf(session.sourceLanguage) || auto}
          options={LANG_CODES.map((item) => item.label)}
          disabled={locked}
          onValueChange={choose}
        />
      ) : (
        <Button type="button" size="xs" variant="ghost" disabled={locked} onClick={() => setEditing(true)}>
          {xt('dub.change_source')}
        </Button>
      )}
      <Dialog open={pending !== undefined} onOpenChange={(open) => !open && setPending(undefined)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{xt('dub.change_source_title')}</DialogTitle>
            <DialogDescription>{xt('dub.change_source_body')}</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <DialogClose render={<Button variant="outline" />}>{t('common.cancel')}</DialogClose>
            <Button variant="destructive" onClick={() => apply(pending || undefined)}>
              {xt('dub.change_source_confirm')}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
