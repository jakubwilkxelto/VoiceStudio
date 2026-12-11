// XELTO fork: name the segments that block a dub plan (fork plan B2).
//
// The server reports every blocking cue (`backend/services/dub_issues.py`:
// number, times, reason, the cue it overlaps), but upstream's banner only said
// "fix the marked ranges" with one button for the first issue.
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { moveResizeDubSegment } from '@/features/dub/dub-session';
import { formatTimestamp } from '@shared/utils/timeFormat';
import { useXt } from './i18n';

export interface XeltoPlanIssue {
  segment_id: string;
  code: string;
  cue?: number;
  start?: number;
  end?: number;
  overlaps_cue?: number;
  collides_with_cue?: number;
  media_duration?: number;
}

/** How many issues are listed before "and N more". */
export const SHOWN = 5;

const REASONS: Record<string, string> = {
  dub_cue_beyond_media: 'plan.beyond_media',
  dub_cue_overlap: 'plan.overlap',
  dub_cue_invalid_window: 'plan.invalid_window',
  dub_cue_too_short: 'plan.too_short',
  dub_segment_id_collision: 'plan.id_collision',
};

const time = (seconds: number) => formatTimestamp(seconds, { decimals: 3 });

/** An overshoot the editor can fix by ending the segment with the recording. */
export function trimmable(issue: XeltoPlanIssue): boolean {
  return (
    issue.code === 'dub_cue_beyond_media' &&
    typeof issue.start === 'number' &&
    typeof issue.media_duration === 'number' &&
    issue.start < issue.media_duration
  );
}

export function XeltoPlanIssues({
  issues,
  onFix,
}: {
  issues: XeltoPlanIssue[];
  onFix?: (segmentId: string) => void;
}) {
  const { t } = useTranslation();
  const xt = useXt();
  if (!issues.length) return null;
  return (
    <ul data-slot="xelto-plan-issues" className="mt-2 space-y-1.5">
      {issues.slice(0, SHOWN).map((issue) => (
        <li key={`${issue.code}:${issue.segment_id}`} className="flex flex-wrap items-center gap-2 text-xs">
          <span className="min-w-0 flex-1">
            <span className="font-medium">
              {issue.cue ? t('dub.issue_segment', { number: issue.cue }) : issue.segment_id}
            </span>
            {typeof issue.start === 'number' && typeof issue.end === 'number' && (
              <span className="text-muted-foreground">
                {' '}
                · {time(issue.start)}–{time(issue.end)}
              </span>
            )}
            {' — '}
            {xt(REASONS[issue.code] ?? 'plan.other', {
              cue: issue.overlaps_cue ?? issue.collides_with_cue,
              end: typeof issue.media_duration === 'number' ? time(issue.media_duration) : '',
            })}
          </span>
          {trimmable(issue) && (
            <Button
              size="xs"
              variant="outline"
              onClick={() => moveResizeDubSegment(issue.segment_id, { start: issue.start!, end: issue.media_duration! }, 'end')}
            >
              {xt('plan.trim')}
            </Button>
          )}
          {onFix && (
            <Button size="xs" variant="outline" onClick={() => onFix(issue.segment_id)}>
              {t('dub.issue_locate')}
            </Button>
          )}
        </li>
      ))}
      {issues.length > SHOWN && (
        <li className="text-xs text-muted-foreground">{xt('plan.more', { count: issues.length - SHOWN })}</li>
      )}
    </ul>
  );
}
