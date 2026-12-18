"""Language models in the Ollama service (fork plan K5).

The app only manages models in an Ollama the operator runs next to it: the
address comes from ``XELTO_OLLAMA_URL`` (set by deploy/docker-compose.keycloak.yml
to the ``ollama`` service on a network only the backend joins), never from a
request. Ollama has no authentication, so it must not be reachable from
anywhere else; see docs/fork/engine-catalog.md.

A model is downloaded (``/api/pull``) only when an administrator asks for one
listed in a catalog manifest. Using it as the app's LLM goes through upstream's
own Ollama provider (``OLLAMA_BASE_URL``), so translation, workflows and the
agent pick it up unchanged.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field

logger = logging.getLogger("omnivoice.xelto.engine_catalog")

ENV = "XELTO_OLLAMA_URL"
_URL = re.compile(r"https?://[^\s/@]+(?::\d+)?/?\Z")
_TAGS_TIMEOUT_S = 3.0
_PULL_TIMEOUT_S = 6 * 3600.0


def base_url() -> str | None:
    value = (os.environ.get(ENV) or "").strip()
    if not value or not _URL.fullmatch(value):
        return None
    return value.rstrip("/")


@dataclass
class PullJob:
    model: str
    state: str = "running"  # running | done | failed
    status: str = ""
    completed: int = 0
    total: int = 0
    error: str | None = None
    started_at: float = field(default_factory=time.time)

    def view(self) -> dict:
        percent = round(100 * self.completed / self.total) if self.total else None
        return {"state": self.state, "status": self.status, "percent": percent, "error": self.error}


_jobs: dict[str, PullJob] = {}
_lock = threading.Lock()


def _client(timeout: float):
    import httpx

    return httpx.Client(base_url=base_url() or "", timeout=timeout, follow_redirects=False,
                        trust_env=False)


def service_state() -> dict:
    """``configured``, ``reachable``, ``version`` and the pulled model names."""
    if base_url() is None:
        return {"configured": False, "reachable": False, "version": None, "models": []}
    try:
        with _client(_TAGS_TIMEOUT_S) as client:
            version = client.get("/api/version").json().get("version")
            models = [m.get("name") for m in client.get("/api/tags").json().get("models", [])]
    except Exception as exc:  # noqa: BLE001 — a stopped service is a state, not an error
        logger.info("ollama not reachable: %s", type(exc).__name__)
        return {"configured": True, "reachable": False, "version": None, "models": []}
    return {"configured": True, "reachable": True, "version": version,
            "models": [m for m in models if isinstance(m, str)]}


def is_pulled(model: str, pulled: list[str]) -> bool:
    """Ollama lists ``name:tag``; a manifest without a tag means ``latest``."""
    wanted = model if ":" in model.rsplit("/", 1)[-1] else f"{model}:latest"
    return wanted.casefold() in {name.casefold() for name in pulled}


def job(model: str) -> dict | None:
    with _lock:
        current = _jobs.get(model)
        return current.view() if current else None


def start_pull(model: str) -> dict:
    if base_url() is None:
        raise RuntimeError("Ollama is not configured on this server")
    with _lock:
        current = _jobs.get(model)
        if current and current.state == "running":
            return current.view()
        current = _jobs[model] = PullJob(model)
    threading.Thread(target=_pull, args=(current,), daemon=True, name=f"ollama-pull-{model}").start()
    return current.view()


def _pull(current: PullJob) -> None:
    layers: dict[str, tuple[int, int]] = {}
    try:
        with _client(_PULL_TIMEOUT_S) as client, client.stream(
            "POST", "/api/pull", json={"model": current.model, "stream": True}
        ) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line:
                    continue
                event = json.loads(line)
                if event.get("error"):
                    raise RuntimeError(str(event["error"])[:300])
                digest = event.get("digest")
                if digest and event.get("total"):
                    layers[digest] = (int(event.get("completed") or 0), int(event["total"]))
                with _lock:
                    current.status = str(event.get("status") or "")[:120]
                    current.completed = sum(done for done, _ in layers.values())
                    current.total = sum(total for _, total in layers.values())
        with _lock:
            current.state = "done"
            current.completed = current.total
        logger.info("ollama: %s pulled", current.model)
    except Exception as exc:  # noqa: BLE001
        with _lock:
            current.state = "failed"
            current.error = str(exc)[:300] or type(exc).__name__
        logger.warning("ollama: pulling %s failed: %s", current.model, current.error)


def delete(model: str) -> None:
    if base_url() is None:
        raise RuntimeError("Ollama is not configured on this server")
    with _client(30.0) as client:
        response = client.request("DELETE", "/api/delete", json={"model": model})
        if response.status_code not in (200, 404):
            response.raise_for_status()
    with _lock:
        _jobs.pop(model, None)
