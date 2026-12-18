"""Catalog engines in the model-licence gate (fork plan K3).

Upstream reads its licence registry from ``backend/config/model_licenses.json``
through ``services.model_acceptance._registry``. A catalog engine has no row
there, which would leave a non-commercial model ungated. This module wraps
that one reader so it returns the file's registry plus one row per catalog
manifest; acceptance, revocation, the licence dialog and every
``ensure_engine_accepted`` call then treat catalog engines exactly like
built-in ones. The file itself is never written.
"""
from __future__ import annotations

import copy
import threading

from xelto.engine_catalog.schema import Manifest, SidecarRuntime

_lock = threading.Lock()
_manifests: tuple[Manifest, ...] = ()
_cache: tuple[dict, tuple, dict] | None = None  # (base, manifests, merged)


def row_id(manifest: Manifest) -> str:
    runtime = manifest.runtime
    if isinstance(runtime, SidecarRuntime) and runtime.weights is not None:
        return runtime.weights.repo
    return f"xelto-catalog/{manifest.id}"


def licence_row(manifest: Manifest) -> dict:
    """A registry row in the shape ``services.model_licenses`` reads."""
    runtime = manifest.runtime
    weights = runtime.weights if isinstance(runtime, SidecarRuntime) else None
    licence = manifest.license
    revision = weights.revision if weights else None
    return {
        "id": row_id(manifest),
        "license": licence.id,
        "commercial_use": licence.commercial,
        "review_status": "catalog_manifest",
        "credit": licence.credit or manifest.name,
        "source_url": licence.url,
        "evidence_url": licence.url,
        "revision": revision,
        "runtime_revision": revision,
        "engines": [manifest.id],
        "notes": licence.notes or f"Engine catalog manifest {manifest.id} (XELTO fork).",
        "component_closure": "incomplete",
        # A manifest that says "not commercial" is gated whatever its licence id.
        "commercial_inference": "unknown" if licence.commercial else "restricted",
        "commercial_outputs": "unknown",
        "documents": [],
        "artifacts": [],
        "required_components": [],
        "upstream_access": "unknown",
    }


def merge(base: dict, manifests: tuple[Manifest, ...]) -> dict:
    """*base* plus catalog rows; a repo the file already lists gains the engine id."""
    merged = copy.deepcopy(base)
    rows = merged["models"]
    by_id = {row["id"].casefold(): row for row in rows}
    for manifest in manifests:
        row = licence_row(manifest)
        existing = by_id.get(row["id"].casefold())
        if existing is not None:
            engines = existing.setdefault("engines", [])
            if manifest.id not in engines:
                engines.append(manifest.id)
            continue
        rows.append(row)
        by_id[row["id"].casefold()] = row
    return merged


def set_manifests(manifests: list[Manifest]) -> None:
    global _manifests, _cache
    with _lock:
        _manifests = tuple(manifests)
        _cache = None
    _wrap_registry()


def _wrap_registry() -> None:
    from services import model_acceptance

    if getattr(model_acceptance._registry, "__xelto_catalog__", False):
        return
    original = model_acceptance._registry

    def registry_with_catalog() -> dict:
        global _cache
        base = original()
        with _lock:
            manifests = _manifests
            if not manifests:
                return base
            if _cache is None or _cache[0] is not base or _cache[1] is not manifests:
                _cache = (base, manifests, merge(base, manifests))
            return _cache[2]

    registry_with_catalog.__xelto_catalog__ = True
    registry_with_catalog.__wrapped__ = original
    model_acceptance._registry = registry_with_catalog
