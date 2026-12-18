"""The engine manifest: one YAML file describes one installable engine (fork plan K1).

A manifest only ever *selects* code the fork ships: the adapter that drives the
model lives in ``sidecar/adapters/``. What a manifest may change is data — which
packages go into the engine's own venv, which pinned weights are downloaded,
which languages and capabilities the app advertises. Every field is validated
here, so a hand-written manifest an admin imports cannot smuggle pip options,
an unpinned weights revision or a non-HTTPS source.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = 1

ADAPTERS_DIR = Path(__file__).resolve().parent / "sidecar" / "adapters"

_ID = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z")
_LANG = re.compile(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})?\Z")
_HF_REPO = re.compile(r"[A-Za-z0-9][\w.-]*/[\w.-]+\Z")
_SHA = re.compile(r"[0-9a-f]{40}\Z")
_PYTHON = re.compile(r"3\.(?:9|1[0-4])\Z")
_ADAPTER = re.compile(r"[a-z][a-z0-9_]*\Z")
_MODULE = re.compile(r"[A-Za-z_][\w]*(?:\.[A-Za-z_][\w]*)*\Z")
_WEIGHT_FILE = re.compile(r"[\w.\-*?/\[\]]+\Z")
# A PEP 508 requirement without a direct URL, environment marker or pip option:
# ``name``, ``name[extra]``, ``name==1.2``, ``name>=1,<2``. Anything else — ``-e``,
# ``--index-url``, ``pkg @ https://…`` — is refused.
_REQUIREMENT = re.compile(
    r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?"
    r"(?:\[[A-Za-z0-9._-]+(?:,[A-Za-z0-9._-]+)*\])?"
    r"(?:\s*(?:===|==|~=|!=|<=|>=|<|>)\s*[A-Za-z0-9.*+!_-]+"
    r"(?:\s*,\s*(?:===|==|~=|!=|<=|>=|<|>)\s*[A-Za-z0-9.*+!_-]+)*)?\Z"
)
_TORCH_PIN = re.compile(r"(torch|torchaudio|torchvision)==\d+\.\d+(?:\.\d+)?\Z")

Kind = Literal["tts", "asr", "separation", "vc", "sfx", "music", "llm"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Text(_Strict):
    en: str = Field(min_length=1, max_length=400)
    pl: str = Field(min_length=1, max_length=400)


class License(_Strict):
    #: SPDX-like id the app's licence categories understand (MIT, Apache-2.0,
    #: CC-BY-NC-4.0, …). An id nobody mapped is treated as unknown: gated.
    id: str = Field(min_length=1, max_length=80)
    #: False marks a non-commercial or research-only model: it stays unusable
    #: until an admin accepts its terms in the app.
    commercial: bool
    url: str
    credit: str = Field(default="", max_length=200)
    notes: str = Field(default="", max_length=1000)

    @field_validator("url")
    @classmethod
    def _https(cls, value: str) -> str:
        return _https_url(value)


class Capabilities(_Strict):
    cloning: bool = False
    voice_design: bool = False
    emotion: bool = False
    #: How the engine reads a delivery instruction: not at all, free prose, or tags.
    instruct: Literal["none", "freeform", "tags"] = "none"
    streaming: bool = False


class Requirements(_Strict):
    #: ``required``: no CPU fallback; ``recommended``: runs on the CPU, slowly.
    cuda: Literal["required", "recommended", "none"] = "recommended"
    vram_gb: float = Field(default=0, ge=0, le=200)
    disk_gb: float = Field(default=5, gt=0, le=500)


class Weights(_Strict):
    repo: str
    #: Exact Hugging Face commit: weights never float with a branch.
    revision: str
    #: Files of the repo to download (huggingface_hub ``allow_patterns``).
    files: tuple[str, ...] = Field(default=(), max_length=64)
    #: A file whose presence proves the download is the expected model.
    config: str = "config.json"
    gb: float = Field(default=1, gt=0, le=400)

    @field_validator("repo")
    @classmethod
    def _repo(cls, value: str) -> str:
        if not _HF_REPO.fullmatch(value):
            raise ValueError("weights.repo must be a Hugging Face repo id (owner/name)")
        return value

    @field_validator("revision")
    @classmethod
    def _revision(cls, value: str) -> str:
        if not _SHA.fullmatch(value):
            raise ValueError("weights.revision must be a full 40-character commit sha")
        return value

    @field_validator("files")
    @classmethod
    def _files(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for name in value:
            if not _WEIGHT_FILE.fullmatch(name) or ".." in name or name.startswith("/"):
                raise ValueError(f"weights.files: invalid pattern {name!r}")
        return value

    @field_validator("config")
    @classmethod
    def _config(cls, value: str) -> str:
        if not _WEIGHT_FILE.fullmatch(value) or ".." in value or value.startswith("/"):
            raise ValueError("weights.config: invalid file name")
        return value


class SidecarRuntime(_Strict):
    """The engine runs from its own venv, in a sidecar process the app owns."""

    type: Literal["sidecar"]
    #: Module in ``sidecar/adapters/`` that drives the model.
    adapter: str
    python: str = "3.11"
    packages: tuple[str, ...] = Field(min_length=1, max_length=40)
    #: Exact torch build pins; the installer picks CUDA/CPU/ROCm wheels for the host.
    torch: tuple[str, ...] = Field(default=(), max_length=3)
    #: Versions forced over what the packages declare (``uv pip --overrides``).
    overrides: tuple[str, ...] = Field(default=(), max_length=20)
    #: Modules whose import proves the venv works (one name or a list).
    probe: tuple[str, ...] = Field(min_length=1, max_length=8)
    weights: Optional[Weights] = None
    sample_rate: int = Field(default=24000, ge=8000, le=192000)
    #: Free-form adapter settings (strings, numbers, booleans only).
    options: dict[str, Union[str, int, float, bool]] = Field(default_factory=dict)

    @field_validator("adapter")
    @classmethod
    def _adapter(cls, value: str) -> str:
        if not _ADAPTER.fullmatch(value) or not (ADAPTERS_DIR / f"{value}.py").is_file():
            raise ValueError(f"unknown adapter {value!r}: adapters ship with the app")
        return value

    @field_validator("python")
    @classmethod
    def _python(cls, value: str) -> str:
        if not _PYTHON.fullmatch(value):
            raise ValueError("python must be a minor version such as 3.11")
        return value

    @field_validator("packages", "overrides")
    @classmethod
    def _requirements(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for item in value:
            if not _REQUIREMENT.fullmatch(item.strip()):
                raise ValueError(f"not a plain package requirement: {item!r}")
        return tuple(item.strip() for item in value)

    @field_validator("torch")
    @classmethod
    def _torch(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for item in value:
            if not _TORCH_PIN.fullmatch(item):
                raise ValueError(f"torch pins must be exact (torch==2.7.0): {item!r}")
        return value

    @field_validator("probe", mode="before")
    @classmethod
    def _probe(cls, value):
        modules = (value,) if isinstance(value, str) else tuple(value or ())
        for module in modules:
            if not isinstance(module, str) or not _MODULE.fullmatch(module):
                raise ValueError("probe must be dotted module names")
        return modules

    @field_validator("options")
    @classmethod
    def _options(cls, value: dict) -> dict:
        if len(value) > 32 or any(not _ADAPTER.fullmatch(k) for k in value):
            raise ValueError("options: at most 32 snake_case keys")
        if any(isinstance(v, str) and len(v) > 500 for v in value.values()):
            raise ValueError("options: string values are limited to 500 characters")
        return value


class OpenAIHttpRuntime(_Strict):
    """A TTS server the admin runs on the private network, speaking the OpenAI audio API."""

    type: Literal["openai-http"]
    #: Up to and including ``/v1``; requests go to ``{base_url}/audio/speech``.
    base_url: str = Field(max_length=300)
    model: str = Field(min_length=1, max_length=200)
    voice: str = Field(default="", max_length=200)
    sample_rate: int = Field(default=24000, ge=8000, le=192000)

    @field_validator("base_url")
    @classmethod
    def _url(cls, value: str) -> str:
        from xelto.engine_catalog.network import EndpointRefused, check_static

        try:
            check_static(value)
        except EndpointRefused as exc:
            raise ValueError(f"base_url: {exc}") from None
        return value.rstrip("/")


class OllamaRuntime(_Strict):
    """A model the Ollama service pulls on the admin's request."""

    type: Literal["ollama"]
    model: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_./:-]*$", max_length=200)


Runtime = Annotated[
    Union[SidecarRuntime, OpenAIHttpRuntime, OllamaRuntime], Field(discriminator="type")
]


class Manifest(_Strict):
    schema_version: int = Field(alias="schema", default=SCHEMA_VERSION)
    id: str
    kind: Kind
    name: str = Field(min_length=1, max_length=80)
    summary: Text
    homepage: str
    license: License
    languages: tuple[str, ...] = Field(default=(), max_length=200)
    capabilities: Capabilities = Capabilities()
    requirements: Requirements = Requirements()
    runtime: Runtime

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    @field_validator("schema_version")
    @classmethod
    def _schema(cls, value: int) -> int:
        if value != SCHEMA_VERSION:
            raise ValueError(f"unsupported manifest schema {value}; this app reads {SCHEMA_VERSION}")
        return value

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        if not _ID.fullmatch(value) or len(value) > 48:
            raise ValueError("id must be lower-case words joined by '-' (max 48 characters)")
        return value

    @field_validator("homepage")
    @classmethod
    def _homepage(cls, value: str) -> str:
        return _https_url(value)

    @field_validator("languages")
    @classmethod
    def _languages(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for code in value:
            if not _LANG.fullmatch(code):
                raise ValueError(f"not a language code: {code!r}")
        return value

    @model_validator(mode="after")
    def _runtime_fits_kind(self) -> "Manifest":
        runtime = self.runtime
        if isinstance(runtime, OllamaRuntime) and self.kind != "llm":
            raise ValueError("an ollama runtime is only for kind: llm")
        if self.kind == "llm" and not isinstance(runtime, OllamaRuntime):
            raise ValueError("kind: llm needs an ollama runtime")
        if isinstance(runtime, OpenAIHttpRuntime):
            # Speech to text from such a server is upstream's own setting
            # (Settings → Models → OpenAI-compatible speech recognition).
            if self.kind != "tts":
                raise ValueError("an openai-http runtime serves kind: tts")
            if self.capabilities.cloning:
                raise ValueError("an openai-http engine has no reference clip, so it cannot clone")
        return self

    @property
    def env_var(self) -> str:
        """Where the installer records the engine's install directory."""
        return "XELTO_ENGINE_" + self.id.upper().replace("-", "_") + "_DIR"


def _https_url(value: str) -> str:
    if not re.fullmatch(r"https://[^\s/@:]+(?:/[^\s]*)?", value):
        raise ValueError("must be an https:// URL without credentials")
    return value


def parse(data: object) -> Manifest:
    """Validate a decoded YAML document; raises ``pydantic.ValidationError``."""
    return Manifest.model_validate(data)
