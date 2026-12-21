"""Engine catalog routes (fork plan K4): list manifests, import and remove the admin's own.

Installing, repairing and removing an engine stays on upstream's
``/engines/sidecar/{engine_id}/install`` routes, which a catalog engine reaches
because :mod:`xelto.engine_catalog.registry` put it into ``SPECS``.

Importing a manifest is as powerful as installing an engine — it decides which
packages a later install puts into a venv — so it carries the same gate:
``require_desktop`` (the desktop's own loopback), which in multi-user mode also
admits a signed-in admin (``xelto.engine_install.ADMIN_INSTALL_ROUTES``).
"""
from __future__ import annotations

import logging
import os

from fastapi import APIRouter, Body, Depends, HTTPException

from api.dependencies import require_admin, require_desktop

from xelto.engine_catalog import licences, ollama
from xelto.engine_catalog.loader import Entry, custom_dir, read_manifest
from xelto.engine_catalog.registry import STATE, register_all
from xelto.engine_catalog.schema import Manifest, OllamaRuntime, SidecarRuntime

logger = logging.getLogger("omnivoice.xelto.engine_catalog")

ROUTE_PREFIX = "/xelto/engine-catalog"
LIST_ROUTE = ROUTE_PREFIX
VALIDATE_ROUTE = ROUTE_PREFIX + "/validate"
IMPORT_ROUTE = ROUTE_PREFIX + "/manifests"
REMOVE_ROUTE = ROUTE_PREFIX + "/manifests/{engine_id}"
OLLAMA_PULL_ROUTE = ROUTE_PREFIX + "/ollama/{engine_id}/pull"
OLLAMA_REMOVE_ROUTE = ROUTE_PREFIX + "/ollama/{engine_id}"
#: Routes that change what the server installs or downloads (admin in multi-user).
MANIFEST_WRITE_ROUTES = frozenset({IMPORT_ROUTE, REMOVE_ROUTE, OLLAMA_PULL_ROUTE, OLLAMA_REMOVE_ROUTE})

router = APIRouter(tags=["xelto-engine-catalog"])


def _install_status(manifest: Manifest) -> dict | None:
    if not isinstance(manifest.runtime, SidecarRuntime) or manifest.id not in STATE.registered:
        return None
    from services import sidecar_install

    try:
        status = sidecar_install.get_status(manifest.id)
    except KeyError:
        return None
    ok, why = sidecar_install.host_support(sidecar_install.SPECS[manifest.id])
    return {
        "installed": bool(status.get("installed")),
        "repair_available": bool(status.get("repair_available")),
        "managed": bool(status.get("managed")),
        "running": bool((status.get("job") or {}).get("state") == "running"),
        "host_supported": ok,
        "host_reason": why or None,
    }


def _licence(manifest: Manifest) -> dict:
    from services import model_acceptance

    repo_id = licences.row_id(manifest)
    try:
        state = model_acceptance.status(repo_id)
    except Exception:  # noqa: BLE001 — the list must render even if the registry is unreadable
        return {"repo_id": repo_id, "category": "unknown", "required": True, "accepted": False,
                "fingerprint": None}
    return {
        "repo_id": repo_id,
        "category": state.get("category"),
        "required": bool(state.get("required")),
        "accepted": bool(state.get("accepted")),
        # What /models/licenses/accept binds the acceptance to.
        "fingerprint": state.get("fingerprint"),
    }


def _ollama_model(manifest: Manifest, service: dict | None) -> dict | None:
    runtime = manifest.runtime
    if not isinstance(runtime, OllamaRuntime) or service is None:
        return None
    return {
        "model": runtime.model,
        "pulled": ollama.is_pulled(runtime.model, service["models"]),
        "job": ollama.job(runtime.model),
    }


def _describe(entry: Entry, service: dict | None = None) -> dict:
    manifest = entry.manifest
    runtime = manifest.runtime
    data = manifest.model_dump(mode="json", by_alias=False,
                               exclude={"runtime": {"options"}, "schema_version": True})
    data.update({
        "origin": entry.origin,
        "runtime_type": runtime.type,
        "install": _install_status(manifest),
        "ollama": _ollama_model(manifest, service),
        "licence": _licence(manifest),
        "weights_gb": runtime.weights.gb if isinstance(runtime, SidecarRuntime) and runtime.weights else None,
    })
    return data


def _host() -> dict:
    try:
        from core.device_caps import detect_host_caps

        caps = detect_host_caps()
        return {"family": caps.family, "vram_gb": caps.vram_gb or None, "device_name": caps.device_name or None}
    except Exception:  # noqa: BLE001
        return {"family": "cpu", "vram_gb": None, "device_name": None}


@router.get(LIST_ROUTE, dependencies=[Depends(require_admin)])
def list_catalog() -> dict:
    wants_ollama = any(isinstance(e.manifest.runtime, OllamaRuntime) for e in STATE.entries.values())
    service = ollama.service_state() if wants_ollama else None
    return {
        "engines": [_describe(entry, service) for entry in STATE.entries.values()],
        "problems": [vars(p) for p in STATE.problems],
        "host": _host(),
        "ollama": service,
    }


def _ollama_entry(engine_id: str) -> OllamaRuntime:
    entry = STATE.entries.get(engine_id)
    if entry is None or not isinstance(entry.manifest.runtime, OllamaRuntime):
        raise HTTPException(status_code=404, detail={
            "code": "model_not_found", "message": "no Ollama model with this id in the catalog"})
    if ollama.base_url() is None:
        raise HTTPException(status_code=409, detail={
            "code": "ollama_not_configured", "message": "Ollama is not configured on this server"})
    return entry.manifest.runtime


@router.post(OLLAMA_PULL_ROUTE, dependencies=[Depends(require_desktop)])
def pull_ollama_model(engine_id: str) -> dict:
    """Download a catalog model into Ollama; only models a manifest names."""
    runtime = _ollama_entry(engine_id)
    return ollama.start_pull(runtime.model)


@router.delete(OLLAMA_REMOVE_ROUTE, dependencies=[Depends(require_desktop)])
def remove_ollama_model(engine_id: str) -> dict:
    runtime = _ollama_entry(engine_id)
    try:
        ollama.delete(runtime.model)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail={
            "code": "ollama_failed", "message": f"Ollama refused: {type(exc).__name__}"}) from None
    return {"removed": runtime.model}


def _parse_or_422(text: str) -> Manifest:
    try:
        return read_manifest(text)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "manifest_invalid", "message": str(exc)}) from None


@router.post(VALIDATE_ROUTE, dependencies=[Depends(require_admin)])
def validate_manifest(manifest: str = Body(..., embed=True, max_length=64 * 1024)) -> dict:
    """Parse a manifest without saving it, for the import preview."""
    parsed = _parse_or_422(manifest)
    existing = STATE.entries.get(parsed.id)
    return {
        "manifest": parsed.model_dump(mode="json", by_alias=False, exclude={"schema_version"}),
        "replaces": existing is not None and existing.origin == "custom",
        "conflict": existing is not None and existing.origin == "shipped",
    }


@router.post(IMPORT_ROUTE, dependencies=[Depends(require_desktop)])
def import_manifest(manifest: str = Body(..., embed=True, max_length=64 * 1024)) -> dict:
    parsed = _parse_or_422(manifest)
    existing = STATE.entries.get(parsed.id)
    if existing is not None and existing.origin == "shipped":
        raise HTTPException(status_code=409, detail={
            "code": "manifest_id_taken", "message": f"{parsed.id!r} is an engine the app ships"})
    folder = custom_dir()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{parsed.id}.yaml"
    tmp = target.with_suffix(".yaml.tmp")
    tmp.write_text(manifest, encoding="utf-8")
    os.replace(tmp, target)
    logger.info("engine catalog: manifest %s imported", parsed.id)
    state = register_all()
    entry = state.entries.get(parsed.id)
    if entry is None:
        problem = next((p.message for p in state.problems if p.file == target.name), "not registered")
        raise HTTPException(status_code=422, detail={"code": "manifest_rejected", "message": problem})
    return _describe(entry)


@router.delete(REMOVE_ROUTE, dependencies=[Depends(require_desktop)])
def remove_manifest(engine_id: str) -> dict:
    entry = STATE.entries.get(engine_id)
    if entry is None or entry.origin != "custom":
        raise HTTPException(status_code=404, detail={
            "code": "manifest_not_found", "message": "no imported manifest with this id"})
    status = _install_status(entry.manifest)
    if status and (status["installed"] or status["managed"] or status["running"]):
        raise HTTPException(status_code=409, detail={
            "code": "engine_installed", "message": "Delete the installed engine first."})
    entry.path.unlink(missing_ok=True)
    logger.info("engine catalog: manifest %s removed", engine_id)
    register_all()
    return {"removed": engine_id}
