"""A TTS engine served by an OpenAI-compatible server on the private network (fork plan K1).

For models the app cannot install itself — an admin runs, say, vLLM-Omni with
Qwen3-TTS in its own container — and adds it to the catalog with a manifest of
``runtime: openai-http``. Speech comes from ``POST {base_url}/audio/speech``
(``base_url`` ends in ``/v1``) as WAV. Built-in voices only: the OpenAI API has
no reference clip, so these engines never clone. Where requests may go:
:mod:`xelto.engine_catalog.network`.
"""
from __future__ import annotations

import io
import logging

from services.tts_backend import TTSBackend

from xelto.engine_catalog.network import EndpointRefused, check_resolved, check_static
from xelto.engine_catalog.schema import Manifest, OpenAIHttpRuntime

logger = logging.getLogger("omnivoice.xelto.engine_catalog")

TIMEOUT_S = 300.0
MAX_AUDIO_BYTES = 64 * 1024 * 1024


class CatalogOpenAITTSBackend(TTSBackend):
    manifest: Manifest
    supports_cloning = False
    supports_voice_design = False
    supports_num_step = False
    supports_guidance_scale = False
    _DEFAULT_SAMPLE_RATE = 24000

    @classmethod
    def is_available(cls) -> tuple[bool, str]:
        # No network probe here: the engine list is refreshed often, and a
        # stopped server is reported by the request that needs it.
        try:
            check_static(cls.manifest.runtime.base_url)
        except EndpointRefused as exc:
            return False, f"{cls.manifest.name}: {exc}"
        return True, "ready"

    @property
    def sample_rate(self) -> int:
        return self._DEFAULT_SAMPLE_RATE

    @property
    def supported_languages(self) -> list[str]:
        return list(self.catalogue_language_codes or ("multi",))

    def generate(self, text, *, ref_audio=None, ref_text=None, instruct=None, language=None,
                 duration=None, description=None, num_step=16, guidance_scale=2.0, speed=1.0,
                 **extras):
        import httpx
        import numpy as np
        import soundfile
        import torch

        self._check_language(language)
        runtime: OpenAIHttpRuntime = self.manifest.runtime
        url = runtime.base_url + "/audio/speech"
        try:
            check_resolved(url)
        except EndpointRefused as exc:
            raise RuntimeError(f"{self.manifest.name}: {exc}") from None
        body = {"model": runtime.model, "input": text, "response_format": "wav",
                "speed": float(speed or 1.0)}
        voice = extras.get("voice") or runtime.voice
        if voice:
            body["voice"] = voice
        if instruct and self.manifest.capabilities.instruct != "none":
            body["instructions"] = instruct
        with httpx.Client(timeout=TIMEOUT_S, follow_redirects=False, trust_env=False) as client:
            with client.stream("POST", url, json=body) as response:
                if response.status_code >= 400:
                    raise RuntimeError(f"{self.manifest.name}: the server answered {response.status_code}")
                audio = bytearray()
                for chunk in response.iter_bytes():
                    audio += chunk
                    if len(audio) > MAX_AUDIO_BYTES:
                        raise RuntimeError(f"{self.manifest.name}: the answer is too large")
        data, rate = soundfile.read(io.BytesIO(bytes(audio)), dtype="float32", always_2d=True)
        mono = torch.from_numpy(np.ascontiguousarray(data.mean(axis=1))).unsqueeze(0)
        if rate != self.sample_rate:
            import torchaudio

            mono = torchaudio.functional.resample(mono, rate, self.sample_rate)
        return mono


def make_openai_tts_class(manifest: Manifest) -> type[CatalogOpenAITTSBackend]:
    runtime = manifest.runtime
    if not isinstance(runtime, OpenAIHttpRuntime):
        raise ValueError(f"{manifest.id}: not an openai-http runtime")
    name = "CatalogHttp_" + "".join(part.title() for part in manifest.id.split("-"))
    caps = manifest.capabilities
    return type(name, (CatalogOpenAITTSBackend,), {
        "__module__": __name__,
        "manifest": manifest,
        "id": manifest.id,
        "display_name": manifest.name,
        "catalogue_language_codes": tuple(manifest.languages) or None,
        "supports_emotion": caps.emotion,
        "instruct_vocabulary": "tags" if caps.instruct == "tags" else "freeform",
        "supports_instruct": caps.instruct != "none",
        "gpu_compat": ("cpu",),  # the work happens on the other server
        "_DEFAULT_SAMPLE_RATE": runtime.sample_rate,
    })
