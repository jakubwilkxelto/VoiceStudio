// XELTO fork: narration blocks never end after the recording (fork plan B1).
// The last subtitle's end is rounded independently of the probed media length,
// so it can overshoot by a few tens of milliseconds and block a narration plan.

/** Overshoot treated as rounding; same as backend `xelto/dub_timing.py`. */
export const MEDIA_END_TOLERANCE_S = 0.1;

/** Trim block ends that overshoot `duration` by a rounding error; returns new objects only where changed. */
export function clampDubBlocksToMedia<T extends { start: number; end: number }>(
  blocks: T[],
  duration: number | undefined,
): T[] {
  if (!duration || !Number.isFinite(duration) || duration <= 0) return blocks;
  return blocks.map((block) =>
    block.start < duration && block.end > duration && block.end <= duration + MEDIA_END_TOLERANCE_S
      ? { ...block, end: duration }
      : block,
  );
}
