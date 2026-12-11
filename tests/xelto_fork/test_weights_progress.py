"""Fork plan D4: engine weight downloads report byte progress read from disk."""

from __future__ import annotations

from pathlib import Path

from xelto.weights_progress import JOB_KEY, WeightsProgress, measure

EXPECTED = [("llm.pt", 1000), ("flow.pt", 400), ("config.yaml", 100)]


def _partial(wdir: Path, name: str, size: int) -> None:
    folder = wdir / ".cache" / "huggingface" / "download"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.etag.incomplete").write_bytes(b"x" * size)


def test_counts_finished_files_and_bytes_still_in_flight(tmp_path):
    (tmp_path / "config.yaml").write_bytes(b"c" * 100)
    _partial(tmp_path, "llm", 250)
    assert measure(tmp_path, EXPECTED) == {
        "bytes_done": 350,
        "total_bytes": 1500,
        "pct": round(350 / 1500, 4),
        "files_done": 1,
        "files_total": 3,
    }


def test_a_short_file_is_not_finished(tmp_path):
    (tmp_path / "llm.pt").write_bytes(b"l" * 10)  # an older or partial copy
    assert measure(tmp_path, EXPECTED)["files_done"] == 0


def test_never_reports_more_than_the_total(tmp_path):
    for name, size in EXPECTED:
        (tmp_path / name).write_bytes(b"x" * size)
    _partial(tmp_path, "leftover", 999)
    snapshot = measure(tmp_path, EXPECTED)
    assert snapshot["bytes_done"] == 1500 and snapshot["pct"] == 1.0


def test_without_the_hub_list_only_bytes_are_known(tmp_path):
    _partial(tmp_path, "llm", 42)
    assert measure(tmp_path, None) == {
        "bytes_done": 42,
        "total_bytes": None,
        "pct": None,
        "files_done": None,
        "files_total": None,
    }
    assert measure(tmp_path / "missing", None)["bytes_done"] == 0


def test_sampler_writes_into_the_job_and_stops(tmp_path):
    job: dict = {}
    progress = WeightsProgress(job, tmp_path, interval=0.01)
    progress.expect(EXPECTED)
    assert job[JOB_KEY]["pct"] == 0.0
    (tmp_path / "flow.pt").write_bytes(b"f" * 400)
    progress.stop()
    assert job[JOB_KEY]["bytes_done"] == 400
    assert not progress._thread.is_alive()


def test_the_install_step_samples_during_the_download(tmp_path, monkeypatch):
    """Through the real `_step_fetch_weights`: the job carries `xelto_weights`."""
    import huggingface_hub
    from services import hf_revisions, sidecar_install

    spec = sidecar_install.get_spec("cosyvoice")
    monkeypatch.setattr(sidecar_install, "managed_checkout", lambda _spec: tmp_path)
    monkeypatch.setattr(sidecar_install, "_weights_present", lambda _spec: False)
    expected = [("model.pt", 8)]
    monkeypatch.setattr(hf_revisions, "fetch_revision_files", lambda **_kw: expected)
    seen: list[dict] = []
    job = {"steps": [{"id": "fetch_weights", "state": "running"}], "log": []}

    def fake_download(**kwargs):
        wdir = Path(kwargs["local_dir"])
        seen.append(dict(job[JOB_KEY]))
        (wdir / "model.pt").write_bytes(b"m" * 8)

    monkeypatch.setattr(huggingface_hub, "snapshot_download", fake_download)
    monkeypatch.setattr(sidecar_install, "_log", lambda *_a, **_k: None)
    sidecar_install._step_fetch_weights(spec, job)
    assert seen and seen[0]["files_total"] == 1 and seen[0]["bytes_done"] == 0
    assert job[JOB_KEY]["pct"] == 1.0
