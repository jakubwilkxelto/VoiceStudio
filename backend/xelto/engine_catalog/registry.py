"""Turn manifests into engines the app already knows how to install and run (fork plan K3).

Upstream keeps its engines in plain dictionaries — the installer's ``SPECS``,
the TTS ``_REGISTRY`` and its hint tables. This module adds one entry per
catalog manifest to each at startup, so the existing install button, progress,
repair, uninstall, engine picker and routing work for catalog engines with no
change to upstream code. Licence terms join the acceptance gate the same way
(:mod:`xelto.engine_catalog.licences`).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path

from xelto.engine_catalog.loader import Entry, Problem, load_all
from xelto.engine_catalog.schema import Manifest, OpenAIHttpRuntime, SidecarRuntime
from xelto.engine_catalog.tts import WEIGHTS_SUBDIR, make_tts_class

logger = logging.getLogger("omnivoice.xelto.engine_catalog")

_GIB = 1024 ** 3
INSTALL_HINT = "Installed by an administrator from Settings → Engine catalog (XELTO fork)."


@dataclass
class State:
    entries: dict[str, Entry] = field(default_factory=dict)
    problems: list[Problem] = field(default_factory=list)
    #: ids registered into upstream's tables by this module (removable on reload).
    registered: set[str] = field(default_factory=set)


STATE = State()
_lock = threading.RLock()


def install_revision(manifest: Manifest) -> str:
    """Changes whenever what the installer puts on disk changes, so a changed
    manifest turns an installed engine into one that offers Repair."""
    runtime = manifest.runtime.model_dump(mode="json", exclude={"options", "sample_rate"})
    blob = json.dumps(runtime, sort_keys=True, separators=(",", ":"))
    return "xelto-" + hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def overrides_path(manifest: Manifest) -> Path:
    from core.config import DATA_DIR

    return Path(DATA_DIR) / "xelto" / "engine_catalog" / "overrides" / f"{manifest.id}.txt"


def _override_lines(manifest: Manifest, spec) -> list[str]:
    """The manifest's overrides, with torch pinned to the same host build
    (``+cu128``/``+cpu``) the installer adds as direct requirements: an
    unlabelled override would otherwise replace the labelled pin."""
    from services import sidecar_install

    runtime = manifest.runtime
    lines = [line for line in runtime.overrides
             if line.split("==")[0].strip().lower() not in ("torch", "torchaudio", "torchvision")]
    if runtime.torch:
        lines += [arg for arg in sidecar_install._torch_pin_args(spec)
                  if arg.startswith(("torch==", "torchaudio==", "torchvision=="))]
    return lines


def _write_overrides(manifest: Manifest, spec) -> None:
    """Write the overrides file only when its content changes (the gate runs
    on every engine-list refresh)."""
    path = overrides_path(manifest)
    text = "\n".join(_override_lines(manifest, spec)) + "\n"
    try:
        if path.read_text(encoding="utf-8") == text:
            return
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _host_gate(manifest: Manifest, spec_ref: list):
    """Host check the installer runs before offering and starting an install.

    It also writes the engine's overrides file: the torch build in it depends on
    this host, and the installer reads it right after this check.
    """
    def gate() -> tuple[bool, str]:
        if manifest.requirements.cuda == "required":
            from services.sidecar_install import _host_family

            if _host_family() != "cuda":
                return False, f"{manifest.name} needs an NVIDIA GPU with CUDA."
        if sys.platform == "darwin" and manifest.runtime.torch:
            import platform

            if platform.machine().lower() == "x86_64":
                return False, f"{manifest.name} needs a PyTorch build that has no Intel Mac version."
        if manifest.runtime.overrides and spec_ref:
            _write_overrides(manifest, spec_ref[0])
        return True, ""
    return gate


def build_spec(manifest: Manifest):
    from services.sidecar_install import SidecarSpec

    runtime = manifest.runtime
    assert isinstance(runtime, SidecarRuntime)
    weights = runtime.weights
    install_args: list[str] = list(runtime.packages)
    if runtime.overrides:
        # A URI, not a path: uv splits this option's value on spaces, and data
        # folders under a user's home often have one ("C:\Users\Jan Kowalski").
        install_args += ["--overrides", overrides_path(manifest).resolve().as_uri()]
    spec_ref: list = []
    # No ``invalidate``: the venv is found through the env var on every call
    # (nothing memoised), and ``_persist`` advances the sidecar revision, which
    # replaces a running process with one from the new install.
    spec = SidecarSpec(
        engine_id=manifest.id,
        display_name=manifest.name,
        repo_url="",
        tarball_url="",
        checkout_dirname=manifest.id,
        env_var=manifest.env_var,
        probe_module=runtime.probe[0],
        probe_code="\n".join(f"import {module}" for module in runtime.probe),
        has_source=False,
        venv_args=("--python", runtime.python),
        install_args=tuple(install_args),
        torch_pins=tuple(runtime.torch),
        weights_repo_id=weights.repo if weights else None,
        weights_revision=weights.revision if weights else None,
        weights_subdir=WEIGHTS_SUBDIR,
        weights_config_names=(weights.config,) if weights else ("config.json",),
        weights_allow_patterns=tuple(weights.files) if weights else (),
        docs_path="docs/fork/engine-catalog.md",
        required_bytes=int(manifest.requirements.disk_gb * _GIB),
        weights_bytes=int(weights.gb * _GIB) if weights else None,
        install_revision=install_revision(manifest),
        host_supported=_host_gate(manifest, spec_ref),
    )
    spec_ref.append(spec)
    return spec


def _register_tts(manifest: Manifest) -> None:
    from services import sidecar_install, tts_backend

    sidecar_install.SPECS[manifest.id] = build_spec(manifest)
    tts_backend._REGISTRY[manifest.id] = make_tts_class(manifest)
    tts_backend._INSTALL_HINTS[manifest.id] = INSTALL_HINT


def _register_http_tts(manifest: Manifest) -> None:
    from services import tts_backend

    from xelto.engine_catalog.openai_tts import make_openai_tts_class

    tts_backend._REGISTRY[manifest.id] = make_openai_tts_class(manifest)
    tts_backend._INSTALL_HINTS[manifest.id] = (
        f"Served by {manifest.runtime.base_url} on the private network (XELTO engine catalog).")


def _unregister(engine_id: str) -> None:
    from services import sidecar_install, tts_backend

    sidecar_install.SPECS.pop(engine_id, None)
    dict.pop(tts_backend._REGISTRY, engine_id, None)
    tts_backend._INSTALL_HINTS.pop(engine_id, None)


def unregister_all() -> None:
    """Take every catalog engine out of upstream's tables (tests restore a clean app)."""
    with _lock:
        for engine_id in list(STATE.registered):
            _unregister(engine_id)
        STATE.registered.clear()
        STATE.entries = {}
        STATE.problems = []
        from xelto.engine_catalog import licences

        licences.set_manifests([])


def _taken_by_upstream(engine_id: str) -> bool:
    from services import sidecar_install, tts_backend

    if engine_id in STATE.registered:
        return False
    return (engine_id in tts_backend._REGISTRY or engine_id in sidecar_install.SPECS
            or engine_id in tts_backend._LAZY_REGISTRY)


def register_all() -> State:
    """(Re)load every manifest and register the engines it describes.

    Safe to call again after an admin imports or removes a manifest: engines
    this module registered before are replaced, upstream engines never are.
    """
    with _lock:
        entries, problems = load_all()
        for engine_id in list(STATE.registered):
            _unregister(engine_id)
        STATE.registered.clear()
        STATE.entries = {}
        for entry in entries:
            manifest = entry.manifest
            if _taken_by_upstream(manifest.id):
                problems.append(Problem(entry.path.name, entry.origin,
                                        f"id {manifest.id!r} is a built-in engine"))
                continue
            try:
                if manifest.kind == "tts" and isinstance(manifest.runtime, SidecarRuntime):
                    _register_tts(manifest)
                    STATE.registered.add(manifest.id)
                elif manifest.kind == "tts" and isinstance(manifest.runtime, OpenAIHttpRuntime):
                    _register_http_tts(manifest)
                    STATE.registered.add(manifest.id)
            except Exception as exc:  # noqa: BLE001 — one engine must not stop the rest
                logger.exception("engine catalog: %s could not be registered", manifest.id)
                problems.append(Problem(entry.path.name, entry.origin, f"registration failed: {exc}"))
                continue
            STATE.entries[manifest.id] = entry
        STATE.problems = problems
        from xelto.engine_catalog import licences

        licences.set_manifests([e.manifest for e in STATE.entries.values()])
        return STATE
