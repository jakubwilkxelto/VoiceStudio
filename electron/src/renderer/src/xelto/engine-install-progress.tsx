// XELTO fork: weight download progress while an engine installs (fork plan D4).
//
// Upstream's install row says only "Installing…" and the job's last tqdm event
// stays near 0% under hf-xet. The backend now samples bytes on disk into the
// job (`xelto_weights`, backend/xelto/weights_progress.py); this shows them.
import { Progress } from '@/components/ui/progress';
import { formatBytes } from '@/lib/update-format';
import { useXt } from './i18n';

export interface XeltoWeightsProgress {
  bytes_done: number;
  total_bytes: number | null;
  pct: number | null;
  files_done: number | null;
  files_total: number | null;
}

/** "1.2 GB of 3.4 GB · 2 of 5 files", or the bytes alone without a total. */
export function xeltoWeightsLine(
  progress: XeltoWeightsProgress,
  xt: (key: string, options?: Record<string, unknown>) => string,
) {
  const done = formatBytes(progress.bytes_done);
  if (!progress.total_bytes) return xt('engine.weights_bytes', { done });
  const bytes = xt('engine.weights_of', { done, total: formatBytes(progress.total_bytes) });
  return progress.files_total
    ? `${bytes} · ${xt('engine.weights_files', { done: progress.files_done ?? 0, total: progress.files_total })}`
    : bytes;
}

export function XeltoEngineInstallProgress({
  progress,
  running,
}: {
  progress?: XeltoWeightsProgress | null;
  running: boolean;
}) {
  const xt = useXt();
  if (!running || !progress) return null;
  const line = xeltoWeightsLine(progress, xt);
  const percent = progress.pct == null ? null : Math.round(progress.pct * 100);
  return (
    <div data-slot="xelto-weights-progress" className="flex w-56 max-w-full flex-col gap-1">
      <Progress
        value={percent}
        aria-label={xt('engine.weights_label')}
        aria-valuetext={percent == null ? line : `${percent}% · ${line}`}
      />
      <span className="text-end text-[11px] tabular-nums text-muted-foreground">
        {percent == null ? line : `${percent}% · ${line}`}
      </span>
    </div>
  );
}
