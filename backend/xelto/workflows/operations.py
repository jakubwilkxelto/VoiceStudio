"""Workflow steps as calls to the routes the editor uses, made in-process as the owner.

The same requests ``features/workflows/workflow-operations.ts`` sends, with the
same fields and defaults, through :meth:`XeltoMultiUserMiddleware.dispatch_as`:
the gate's policy, ownership checks and file claims apply to every step, and
nothing calls upstream's services directly, so an upstream refactor of a
route's internals cannot break a server run.
"""
from __future__ import annotations

import asyncio
import logging

import httpx
from starlette.types import ASGIApp

from xelto.workflows.executor import INCOMPLETE, StepFailed
from xelto.workflows.languages import language_code
from xelto.workflows.media import MediaContext, MediaSteps
from xelto.workflows.sound import SoundSteps

logger = logging.getLogger("omnivoice.xelto")

# /generate fields the editor sends for a workflow (DEFAULT_CLONE_SETTINGS);
# num_step is left out so the backend picks the engine's best value, as the
# editor's "quality first" default does.
GENERATE_DEFAULTS = {
    "wav_bits": "16",
    "effect_preset": "broadcast",
    "guidance_scale": "2.0",
    "denoise": "true",
    "t_shift": "0.1",
    "position_temperature": "5.0",
    "class_temperature": "0.0",
    "layer_penalty_factor": "5.0",
    "postprocess_output": "true",
}
BUSY_RETRIES = 6
MAX_RETRY_AFTER = 30.0


def _number(value, default: float) -> str:
    return str(value) if isinstance(value, (int, float)) and not isinstance(value, bool) \
        else str(default)


def _detail(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    if isinstance(detail, dict):
        detail = detail.get("message") or detail.get("reason")
    if isinstance(detail, str) and detail:
        return detail[:500]
    return f"HTTP {response.status_code}"


class InProcessOperations:
    def __init__(self, app: ASGIApp, base_url: str):
        self._client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=base_url,
            timeout=httpx.Timeout(None),
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _request(self, method: str, url: str, **kwargs) -> httpx.Response:
        """One call; a saturated GPU pool (503 + retryable) is waited out, not failed."""
        for attempt in range(BUSY_RETRIES + 1):
            response = await self._client.request(method, url, **kwargs)
            retryable = (response.status_code == 503
                         and response.headers.get("x-omnivoice-retryable") == "true")
            if not retryable or attempt == BUSY_RETRIES:
                break
            try:
                delay = float(response.headers.get("retry-after", "2"))
            except ValueError:
                delay = 2.0
            await asyncio.sleep(min(max(delay, 1.0), MAX_RETRY_AFTER))
        if response.status_code >= 400:
            raise StepFailed(_detail(response))
        return response

    async def speak(self, text: str, step: dict) -> bytes:
        data = {
            **GENERATE_DEFAULTS,
            "text": text,
            "profile_id": step.get("voiceId", ""),
            "language": step.get("language") or "Auto",
            "speed": _number(step.get("speed"), 1),
        }
        response = await self._request("POST", "/generate", data=data)
        dropped = response.headers.get("x-omnivoice-dropped-chunks", "0")
        if dropped.isdigit() and int(dropped) > 0:
            raise StepFailed(INCOMPLETE)
        return response.content

    async def normalize(self, audio: bytes, step: dict) -> bytes:
        response = await self._request(
            "POST", "/tools/normalize-speech",
            data={"target_dbfs": _number(step.get("targetDb"), -2)},
            files={"audio": ("workflow.wav", audio, "audio/wav")},
        )
        return response.content

    async def transcribe(self, audio: bytes, step: dict) -> str:
        readiness = await self._request("GET", "/dictation/readiness",
                                        params={"purpose": "transcribe"})
        if not readiness.json().get("ready"):
            raise StepFailed("workflowRun.asr_required")
        response = await self._request(
            "POST", "/transcribe",
            data={"mode": "reference", "refine": "false"},
            files={"audio": ("workflow.wav", audio, "application/octet-stream")},
        )
        text = response.json().get("text")
        return text if isinstance(text, str) else ""

    async def convert(self, audio: bytes, step: dict) -> bytes:
        response = await self._request(
            "POST", "/convert",
            data={"profile_id": step.get("voiceId", ""), "match_duration": "1"},
            files={"audio": ("workflow.wav", audio, "application/octet-stream")},
        )
        url = response.json().get("audio_url")
        if not isinstance(url, str) or not url.startswith("/audio/"):
            raise StepFailed(INCOMPLETE)
        return (await self._request("GET", url)).content

    async def translate(self, text: str, step: dict) -> str:
        chosen = step.get("provider")
        provider = chosen if chosen in ("nllb", "openai") else "argos"
        # The LLM translator takes a style note (fork G6.4); the others would ignore it.
        style = str(step.get("text") or "").strip() if provider == "openai" else ""
        response = await self._request("POST", "/dub/translate", json={
            "segments": [{"id": "workflow", "text": text}],
            "source_lang": language_code(step.get("sourceLanguage")),
            "target_lang": language_code(step.get("language"), regional=True),
            "provider": provider,
            "quality": "fast",
            "auto_glossary": False,
            "reflect": False,
            "condense": False,
            **({"translation_instructions": style[:5000]} if style else {}),
        })
        translated = next((s for s in response.json().get("translated") or []
                           if isinstance(s, dict) and s.get("id") == "workflow"), None)
        if not translated or translated.get("error"):
            raise StepFailed((translated or {}).get("error") or INCOMPLETE)
        return translated.get("text") or ""


class ServerOperations(MediaSteps, SoundSteps, InProcessOperations):
    """The editor's steps plus the server-only tool steps (fork G2.2, G2.3) and media
    steps (fork G4, :mod:`xelto.workflows.media`).

    ``secrets`` are the owner's, decrypted once for this run and kept in memory;
    ``servers`` are the owner's MCP servers; ``media`` says whose files the media
    steps use.
    """

    def __init__(self, app: ASGIApp, base_url: str, outbound, secrets: dict[str, str],
                 servers: dict | None = None, media: MediaContext | None = None):
        super().__init__(app, base_url)
        self._outbound = outbound
        self._secrets = secrets
        self._servers = servers or {}
        self._media = media or MediaContext(owner="", workflow="")

    async def mcp(self, text: str, step: dict, item: dict) -> str:
        from xelto.workflows.mcp_client import call_mcp_step

        return await call_mcp_step(step.get("mcp") or {}, self._servers, value=text,
                                   item_name=str(item.get("name", "")), secrets=self._secrets)

    async def llm(self, text: str, step: dict) -> str:
        from xelto.workflows.llm_step import run_llm

        return await run_llm(step, text)

    async def agent(self, text: str, step: dict, item: dict) -> str:
        from xelto.workflows.agent import run_agent

        answer, turns = await run_agent(step, text, servers=self._servers,
                                        secrets=self._secrets, outbound=self._outbound,
                                        item_name=str(item.get("name", "")))
        item["agent_steps"] = item.get("agent_steps", 0) + turns
        return answer

    async def http(self, text: str, step: dict, item: dict) -> str:
        from xelto.workflows.outbound import call_http_step

        return await call_http_step(self._outbound, step.get("http") or {}, value=text,
                                    item_name=str(item.get("name", "")), secrets=self._secrets)
