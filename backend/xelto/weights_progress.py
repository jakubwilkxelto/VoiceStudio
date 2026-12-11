"""Byte progress of an engine's weight download, read from disk (fork plan D4).

Upstream mirrors the last tqdm event of ``snapshot_download`` into the sidecar
install job (``weights_progress``). That event is one file's bar or the
"Fetching N files" counter, whichever reported last; under hf-xet the byte bars
often never advance while a file transfers, and the counter moves only when a
whole file lands. A multi-GB ``llm.pt`` therefore showed 0% for minutes while
the download ran at full speed.

This sampler does not depend on tqdm. The Hub's file list for the revision
(``hf_revisions.fetch_revision_files``, which the install step already asks
for) gives the total; once a second it adds the finished files in the target
folder to the partial ``*.incomplete`` files ``huggingface_hub`` writes under
``<local_dir>/.cache/huggingface/download``. The result goes into the job as
``xelto_weights``, which ``get_status`` serializes as is.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

JOB_KEY = "xelto_weights"
_INTERVAL_S = 1.0


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def measure(wdir: Path, expected: Optional[list[tuple[str, int]]]) -> dict:
    """One progress snapshot: bytes on disk against the revision's file list."""
    partial_dir = wdir / ".cache" / "huggingface" / "download"
    try:
        partials = list(partial_dir.rglob("*.incomplete")) if partial_dir.is_dir() else []
    except OSError:
        partials = []
    in_flight = sum(_size(path) for path in partials)
    if not expected:
        return {
            "bytes_done": in_flight,
            "total_bytes": None,
            "pct": None,
            "files_done": None,
            "files_total": None,
        }
    done_bytes = 0
    files_done = 0
    for name, size in expected:
        actual = _size(wdir / name)
        if actual > 0 and (size <= 0 or actual == size):
            files_done += 1
            done_bytes += actual
    total = sum(max(size, 0) for _, size in expected)
    bytes_done = min(done_bytes + in_flight, total) if total else done_bytes + in_flight
    return {
        "bytes_done": bytes_done,
        "total_bytes": total or None,
        "pct": round(bytes_done / total, 4) if total else None,
        "files_done": files_done,
        "files_total": len(expected),
    }


class WeightsProgress:
    """Samples ``measure`` into ``job[JOB_KEY]`` until :meth:`stop`."""

    def __init__(self, job: dict, wdir: Path, *, interval: float = _INTERVAL_S):
        self._job = job
        self._wdir = Path(wdir)
        self._expected: Optional[list[tuple[str, int]]] = None
        self._interval = interval
        self._stopped = threading.Event()
        self._thread = threading.Thread(target=self._run, name="xelto-weights-progress", daemon=True)
        self._thread.start()

    def expect(self, expected: Optional[list[tuple[str, int]]]) -> None:
        """The revision's ``[(name, size)]``, or None when the Hub could not say."""
        self._expected = list(expected) if expected else None
        self.sample()

    def sample(self) -> None:
        try:
            self._job[JOB_KEY] = measure(self._wdir, self._expected)
        except Exception:  # noqa: BLE001 — progress is advisory, never break the install
            logger.debug("weight progress sample failed", exc_info=True)

    def _run(self) -> None:
        while not self._stopped.wait(self._interval):
            self.sample()

    def stop(self) -> None:
        self._stopped.set()
        self._thread.join(timeout=2)
        self.sample()
