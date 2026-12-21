"""Read engine manifests: the ones the fork ships, then those an admin imported.

A broken manifest never stops the app: it is left out and reported, so the
catalog page can say which file is wrong and why. An imported manifest may not
reuse the id of a shipped one; a shipped id always wins.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import ValidationError

from xelto.engine_catalog.schema import Manifest, parse

logger = logging.getLogger("omnivoice.xelto.engine_catalog")

SHIPPED_DIR = Path(__file__).resolve().parent / "manifests"
MAX_MANIFEST_BYTES = 64 * 1024


@dataclass(frozen=True)
class Entry:
    manifest: Manifest
    origin: str  # "shipped" | "custom"
    path: Path


@dataclass(frozen=True)
class Problem:
    file: str
    origin: str
    message: str


def custom_dir() -> Path:
    from core.config import DATA_DIR

    return Path(DATA_DIR) / "xelto" / "engine_catalog" / "custom"


def read_manifest(text: str) -> Manifest:
    """Parse one manifest's YAML text. Raises ``ValueError`` with a readable reason."""
    if len(text.encode("utf-8")) > MAX_MANIFEST_BYTES:
        raise ValueError("manifest is larger than 64 KiB")
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValueError(f"not valid YAML: {exc}") from None
    if not isinstance(data, dict):
        raise ValueError("a manifest is a YAML mapping")
    try:
        return parse(data)
    except ValidationError as exc:
        raise ValueError(describe(exc)) from None


def describe(exc: ValidationError) -> str:
    parts = []
    for error in exc.errors()[:6]:
        where = ".".join(str(p) for p in error.get("loc", ())) or "manifest"
        parts.append(f"{where}: {error.get('msg', 'invalid')}")
    return "; ".join(parts)


def _read_dir(folder: Path, origin: str) -> tuple[list[Entry], list[Problem]]:
    entries: list[Entry] = []
    problems: list[Problem] = []
    if not folder.is_dir():
        return entries, problems
    for path in sorted(folder.glob("*.yaml")):
        try:
            manifest = read_manifest(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError) as exc:
            problems.append(Problem(path.name, origin, str(exc)))
            logger.warning("engine catalog: %s manifest %s skipped: %s", origin, path.name, exc)
            continue
        entries.append(Entry(manifest, origin, path))
    return entries, problems


def load_all() -> tuple[list[Entry], list[Problem]]:
    shipped, problems = _read_dir(SHIPPED_DIR, "shipped")
    custom, custom_problems = _read_dir(custom_dir(), "custom")
    problems += custom_problems
    entries: dict[str, Entry] = {}
    for entry in shipped + custom:
        mid = entry.manifest.id
        if mid in entries:
            problems.append(Problem(entry.path.name, entry.origin,
                                    f"id {mid!r} is already used by {entries[mid].path.name}"))
            continue
        entries[mid] = entry
    return list(entries.values()), problems
