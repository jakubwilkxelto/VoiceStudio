"""The multi-user compose keeps saved secrets readable across rebuilds."""
from pathlib import Path

import yaml

COMPOSE = Path(__file__).resolve().parents[2] / "deploy" / "docker-compose.keycloak.yml"


class _ComposeLoader(yaml.SafeLoader):
    """SafeLoader that accepts Compose's !override / !reset merge tags."""


_ComposeLoader.add_multi_constructor(
    "!", lambda loader, suffix, node: loader.construct_object(node, deep=True)
    if not isinstance(node, yaml.ScalarNode) else loader.construct_scalar(node)
)


def test_app_container_has_a_fixed_hostname():
    # The image's /etc/machine-id is empty, so services/_secret_key.py derives
    # the key for saved LLM keys and the HF token from hostname + user. The
    # default hostname (container id) changes on every rebuild.
    service = yaml.load(COMPOSE.read_text(encoding="utf-8"), Loader=_ComposeLoader)[
        "services"]["voicestudio"]
    assert service.get("hostname") == "voicestudio"


def _compose() -> dict:
    return yaml.load(COMPOSE.read_text(encoding="utf-8"), Loader=_ComposeLoader)


def test_ollama_is_reachable_only_from_the_app():
    """Fork plan K5: Ollama has no sign-in, so nothing but the backend may reach it."""
    services = _compose()["services"]
    ollama = services["ollama"]
    assert "ports" not in ollama and "expose" not in ollama
    assert ollama["networks"] == ["llm"]
    joined = {name for name, svc in services.items() if "llm" in (svc.get("networks") or [])}
    assert joined == {"voicestudio", "ollama"}
    # The app keeps its default network (proxy, Keycloak) next to the llm one.
    assert set(services["voicestudio"]["networks"]) == {"default", "llm"}


def test_ollama_image_is_pinned_by_digest():
    image = _compose()["services"]["ollama"]["image"]
    assert "@sha256:" in image and len(image.split("@sha256:")[1]) == 64
