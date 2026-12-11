// XELTO fork: low-confidence spoken-language detections, by dub job id (fork plan A4).
// Kept apart from `dub-source-language.tsx` so `dub-session.ts` can record them
// without importing UI that imports the session back.
import { Store } from '@tanstack/store';

/** Not persisted: a fresh transcription sends it again. */
export const xeltoSourceWarnings = new Store<Record<string, boolean>>({});

export function noteXeltoSourceWarning(jobId: string | null | undefined, warning: unknown) {
  if (!jobId) return;
  xeltoSourceWarnings.setState((current) => ({ ...current, [jobId]: Boolean(warning) }));
}
