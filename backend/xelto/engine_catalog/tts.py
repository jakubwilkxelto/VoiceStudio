"""The TTS engine class a catalog manifest becomes (fork plan K3).

Each manifest gets its own subclass of upstream's ``SubprocessBackend``, built
at startup with the manifest's flags, so the engine picker, routing, GPU pool,
idle reaping, licence gate and install button treat it like any built-in
sidecar engine. The process it spawns is ``sidecar/runner.py`` under the
venv the one-click installer made.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

from services.subprocess_backend import SubprocessBackend

from xelto.engine_catalog.schema import Manifest, SidecarRuntime

RUNNER = Path(__file__).resolve().parent / "sidecar" / "runner.py"
WEIGHTS_SUBDIR = "weights"


class CatalogTTSBackend(SubprocessBackend):
    """Base for catalog TTS engines; :func:`make_tts_class` fills in the manifest."""

    manifest: Manifest
    supports_float_transport = True
    supports_generation_seed = True
    supports_num_step = False
    supports_guidance_scale = False
    _DEFAULT_SAMPLE_RATE = 24000

    @classmethod
    def _install_dir(cls) -> Path | None:
        value = os.environ.get(cls.manifest.env_var)
        return Path(value) if value else None

    @classmethod
    def _weights_dir(cls) -> Path | None:
        root = cls._install_dir()
        runtime = cls.manifest.runtime
        if root is None or not isinstance(runtime, SidecarRuntime) or runtime.weights is None:
            return None
        return root / WEIGHTS_SUBDIR

    @classmethod
    def is_available(cls) -> tuple[bool, str]:
        from services.sidecar_install import engine_venv_python

        if engine_venv_python(cls.manifest.env_var) is None:
            return False, (f"{cls.manifest.name} is not installed. An administrator installs it "
                           "from Settings → Engine catalog.")
        weights = cls._weights_dir()
        runtime = cls.manifest.runtime
        if weights is not None and not (weights / runtime.weights.config).is_file():
            return False, f"{cls.manifest.name} weights are missing. Repair the engine to download them."
        return True, "ready"

    @classmethod
    def venv_python(cls) -> Path:
        from services.sidecar_install import engine_venv_python

        py = engine_venv_python(cls.manifest.env_var)
        if py is None:
            raise RuntimeError(f"{cls.manifest.name}'s environment is missing. Reinstall it.")
        return py

    @classmethod
    def sidecar_python_hint(cls) -> Path | None:
        from services.sidecar_install import engine_venv_python

        return engine_venv_python(cls.manifest.env_var)

    @classmethod
    def sidecar_script(cls) -> Path:
        return RUNNER

    def extra_spawn_env(self) -> dict[str, str]:
        runtime = self.manifest.runtime
        weights = self._weights_dir()
        return {
            "XELTO_CATALOG_ENGINE": self.manifest.id,
            "XELTO_CATALOG_ADAPTER": runtime.adapter,
            "XELTO_CATALOG_WEIGHTS": str(weights) if weights is not None else "",
            "XELTO_CATALOG_OPTIONS": json.dumps(runtime.options, separators=(",", ":")),
            # Weights come pinned from the installer; the model must not fetch others.
            "HF_HUB_OFFLINE": "1" if weights is not None else os.environ.get("HF_HUB_OFFLINE", ""),
        }

    parent_owned_env = (
        "XELTO_CATALOG_ENGINE", "XELTO_CATALOG_ADAPTER", "XELTO_CATALOG_WEIGHTS",
        "XELTO_CATALOG_OPTIONS",
    )

    @property
    def recv_timeout_s(self) -> float:
        # The first request loads several GB onto the GPU; the sidecar
        # heartbeats meanwhile and every frame re-arms this deadline.
        try:
            value = float(os.environ.get("XELTO_CATALOG_RECV_TIMEOUT_S", "900"))
        except (TypeError, ValueError):
            return 900.0
        return max(30.0, value) if math.isfinite(value) else 900.0

    @property
    def sample_rate(self) -> int:
        return self._DEFAULT_SAMPLE_RATE

    @property
    def supported_languages(self) -> list[str]:
        # A manifest without a language list leaves the check to the model.
        return list(self.catalogue_language_codes or ("multi",))


def _gpu_compat(manifest: Manifest) -> tuple[str, ...]:
    if manifest.requirements.cuda == "required":
        return ("cuda",)
    if manifest.requirements.cuda == "none":
        return ("cpu",)
    return ("cuda", "cpu")


def make_tts_class(manifest: Manifest) -> type[CatalogTTSBackend]:
    """A ``CatalogTTSBackend`` subclass carrying *manifest*'s identity and flags."""
    runtime = manifest.runtime
    if not isinstance(runtime, SidecarRuntime):
        raise ValueError(f"{manifest.id}: only sidecar TTS engines become a local backend")
    caps = manifest.capabilities
    name = "Catalog_" + "".join(part.title() for part in manifest.id.split("-"))
    attrs = {
        "__module__": __name__,
        "__doc__": f"{manifest.name} (engine catalog manifest {manifest.id}).",
        "manifest": manifest,
        "id": manifest.id,
        "display_name": manifest.name,
        "catalogue_language_codes": tuple(manifest.languages) or None,
        "supports_cloning": caps.cloning,
        "supports_voice_design": caps.voice_design,
        "supports_emotion": caps.emotion,
        "instruct_vocabulary": "tags" if caps.instruct == "tags" else "freeform",
        "supports_instruct": caps.instruct != "none",
        "gpu_compat": _gpu_compat(manifest),
        "min_vram_gb": float(manifest.requirements.vram_gb),
        "_DEFAULT_SAMPLE_RATE": runtime.sample_rate,
    }
    return type(name, (CatalogTTSBackend,), attrs)
