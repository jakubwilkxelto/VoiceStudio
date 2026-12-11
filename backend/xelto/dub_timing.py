"""XELTO fork: cue ends that overshoot the media by a rounding error (fork plan B1).

ASR and SRT timestamps are rounded independently of the media's probed
duration, so the last cue can end a few tens of milliseconds after the
recording (2023.62 s against 2023.5726 s in the reported job). Fixed-window
narration then refused the whole plan with ``dub_cue_beyond_media``. A cue
that overshoots by no more than :data:`TOLERANCE_S` is trimmed to the end of
the media; a larger overshoot is a real timing error and is still reported.
"""
from __future__ import annotations

import math

#: Overshoot treated as rounding, in seconds.
TOLERANCE_S = 0.1


def _get(segment, key):
    return segment.get(key) if isinstance(segment, dict) else getattr(segment, key, None)


def _set(segment, key, value) -> None:
    if isinstance(segment, dict):
        segment[key] = value
    else:
        setattr(segment, key, value)


def clamp_to_media(segments, duration, tolerance: float = TOLERANCE_S) -> int:
    """Trim cue ends within *tolerance* past *duration*; return how many changed.

    Works on dict rows (job segments) and request models alike. Unknown or
    zero duration (subtitle-only projects) leaves everything as it is.
    """
    try:
        limit = float(duration or 0.0)
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(limit) or limit <= 0:
        return 0
    changed = 0
    for segment in segments or []:
        try:
            start, end = float(_get(segment, "start")), float(_get(segment, "end"))
        except (TypeError, ValueError):
            continue
        if start < limit < end <= limit + tolerance:
            _set(segment, "end", limit)
            changed += 1
    return changed
