"""Engine catalog (fork plan K1–K4): manifests, registration, licence gate, sidecar, routes."""
from __future__ import annotations

import shutil
import sys
import textwrap
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.dependencies import require_admin, require_desktop
from services import model_acceptance, sidecar_install, tts_backend
from xelto.engine_catalog import loader, registry, router as catalog_router
from xelto.engine_catalog.loader import read_manifest
from xelto.engine_catalog.registry import install_revision, register_all
from xelto.engine_catalog.schema import ADAPTERS_DIR
from xelto.policy import RouteClass, classify

SHA = "0123456789abcdef0123456789abcdef01234567"
SIDECAR_DIR = ADAPTERS_DIR.parent


def manifest(engine_id="test-engine", *, licence="MIT", commercial="true",
             packages="[example-tts==1.0]", adapter="chatterbox_ml", extra="") -> str:
    return textwrap.dedent(f"""\
        schema: 1
        id: {engine_id}
        kind: tts
        name: Test Engine
        summary: {{en: An engine for tests., pl: Silnik do testów.}}
        homepage: https://example.org/engine
        license: {{id: {licence}, commercial: {commercial}, url: https://example.org/licence}}
        languages: [pl, en]
        capabilities: {{cloning: true}}
        runtime:
          type: sidecar
          adapter: {adapter}
          packages: {packages}
          probe: example_tts
          weights: {{repo: example/{engine_id}, revision: {SHA}, config: config.json}}
        """) + extra


@pytest.fixture
def catalog(monkeypatch, tmp_path):
    """Custom manifests from a temporary folder; the real registration is restored after."""
    custom = tmp_path / "custom"
    custom.mkdir()
    monkeypatch.setattr(loader, "custom_dir", lambda: custom)
    monkeypatch.setattr(catalog_router, "custom_dir", lambda: custom)
    monkeypatch.setattr(registry, "overrides_path", lambda m: tmp_path / "overrides" / f"{m.id}.txt")
    yield custom


# ── manifests ───────────────────────────────────────────────────────────────


def test_shipped_manifests_are_valid_and_registered():
    state = register_all()
    shipped = sorted(p.name for p in loader.SHIPPED_DIR.glob("*.yaml"))
    assert shipped, "the fork ships at least one manifest"
    assert not [p for p in state.problems if p.origin == "shipped"]
    assert "chatterbox-multilingual" in state.entries
    assert "chatterbox-multilingual" in tts_backend._REGISTRY
    spec = sidecar_install.SPECS["chatterbox-multilingual"]
    assert spec.has_source is False and spec.weights_revision and len(spec.weights_revision) == 40


@pytest.mark.parametrize("packages", [
    "['--index-url https://evil.example/simple']",
    "['-e /tmp/anything']",
    "['example @ https://evil.example/example.whl']",
    "['example; os_name == \"nt\"']",
])
def test_packages_are_plain_requirements_only(packages):
    with pytest.raises(ValueError, match="plain package requirement"):
        read_manifest(manifest(packages=packages))


@pytest.mark.parametrize("text, message", [
    (manifest(adapter="does_not_exist"), "unknown adapter"),
    (manifest(adapter="../runner"), "unknown adapter"),
    (manifest().replace(SHA, "main"), "40-character"),
    (manifest().replace("https://example.org/engine", "http://example.org/engine"), "https://"),
    (manifest(extra="unexpected: 1\n"), "Extra inputs"),
    (manifest("Bad_Id"), "lower-case"),
    ("- a\n- list\n", "YAML mapping"),
    ("schema: [unclosed", "not valid YAML"),
])
def test_invalid_manifests_are_rejected_with_a_reason(text, message):
    with pytest.raises(ValueError, match=message):
        read_manifest(text)


def test_install_revision_follows_what_is_installed():
    base = read_manifest(manifest())
    assert install_revision(base) == install_revision(read_manifest(manifest()))
    assert install_revision(base) != install_revision(read_manifest(manifest(packages="[example-tts==2.0]")))


# ── registration ────────────────────────────────────────────────────────────


def test_custom_manifest_is_registered_and_listed(catalog):
    (catalog / "test-engine.yaml").write_text(manifest(), encoding="utf-8")
    state = register_all()
    assert "test-engine" in state.entries and state.entries["test-engine"].origin == "custom"
    cls = tts_backend.get_backend_class("test-engine")
    assert cls.supports_cloning is True and cls.display_name == "Test Engine"
    ok, reason = cls.is_available()
    assert not ok and "Engine catalog" in reason
    assert "test-engine" in sidecar_install.installable_engine_ids()
    assert any(row["id"] == "test-engine" for row in tts_backend.list_backends())


def test_removed_manifest_unregisters_its_engine(catalog):
    path = catalog / "test-engine.yaml"
    path.write_text(manifest(), encoding="utf-8")
    register_all()
    path.unlink()
    register_all()
    assert "test-engine" not in tts_backend._REGISTRY
    assert "test-engine" not in sidecar_install.SPECS


def test_builtin_engine_ids_cannot_be_taken(catalog):
    (catalog / "voxcpm2.yaml").write_text(manifest("voxcpm2"), encoding="utf-8")
    original = tts_backend._REGISTRY["voxcpm2"]
    state = register_all()
    assert "voxcpm2" not in state.entries
    assert any("built-in" in p.message for p in state.problems)
    assert tts_backend._REGISTRY["voxcpm2"] is original


def test_shipped_id_wins_over_an_imported_copy(catalog):
    (catalog / "copy.yaml").write_text(manifest("chatterbox-multilingual"), encoding="utf-8")
    state = register_all()
    assert state.entries["chatterbox-multilingual"].origin == "shipped"
    assert any("already used" in p.message for p in state.problems)


def test_a_broken_manifest_does_not_stop_the_others(catalog):
    (catalog / "broken.yaml").write_text("id: [", encoding="utf-8")
    (catalog / "test-engine.yaml").write_text(manifest(), encoding="utf-8")
    state = register_all()
    assert "test-engine" in state.entries
    assert [p.file for p in state.problems] == ["broken.yaml"]


def test_overrides_pin_torch_to_the_host_build(catalog, monkeypatch):
    text = manifest(extra="").replace(
        "probe: example_tts",
        "probe: example_tts\n  torch: [torch==2.7.0]\n  overrides: [torch==2.7.0, numpy<2]")
    (catalog / "test-engine.yaml").write_text(text, encoding="utf-8")
    register_all()
    monkeypatch.setattr(sidecar_install, "_host_family", lambda: "cuda")
    spec = sidecar_install.SPECS["test-engine"]
    assert sidecar_install.host_support(spec) == (True, "")
    written = registry.overrides_path(read_manifest(text)).read_text(encoding="utf-8").split()
    assert written == ["numpy<2", "torch==2.7.0+cu128"]
    assert "--overrides" in spec.install_args


def test_cuda_only_engine_is_not_offered_without_cuda(catalog, monkeypatch):
    text = manifest(extra="requirements: {cuda: required}\n")
    (catalog / "test-engine.yaml").write_text(text, encoding="utf-8")
    register_all()
    monkeypatch.setattr(sidecar_install, "_host_family", lambda: "cpu")
    ok, why = sidecar_install.host_support(sidecar_install.SPECS["test-engine"])
    assert not ok and "CUDA" in why


# ── licence gate ────────────────────────────────────────────────────────────


@pytest.mark.model_licence_gate
def test_non_commercial_manifest_is_gated(catalog):
    (catalog / "test-engine.yaml").write_text(
        manifest(licence="CC-BY-NC-4.0", commercial="false"), encoding="utf-8")
    register_all()
    assert model_acceptance.repos_for_engine("test-engine") == ["example/test-engine"]
    with pytest.raises(model_acceptance.ModelLicenceNotAccepted):
        model_acceptance.ensure_engine_accepted("test-engine")


@pytest.mark.model_licence_gate
def test_research_only_weights_are_gated_even_under_a_permissive_id(catalog):
    (catalog / "test-engine.yaml").write_text(
        manifest(licence="Apache-2.0", commercial="false"), encoding="utf-8")
    register_all()
    assert model_acceptance.status("example/test-engine")["required"] is True


@pytest.mark.model_licence_gate
def test_commercial_manifest_needs_no_acceptance(catalog):
    (catalog / "test-engine.yaml").write_text(manifest(), encoding="utf-8")
    register_all()
    model_acceptance.ensure_engine_accepted("test-engine")


def test_licence_file_rows_are_untouched():
    base = model_acceptance._registry.__wrapped__()
    assert not any("chatterbox-multilingual" in (r.get("engines") or []) for r in base["models"])


# ── sidecar ─────────────────────────────────────────────────────────────────


TONE_ADAPTER = '''
import math

class Engine:
    def __init__(self, weights_dir, device, options):
        self.rate = int(options.get("rate", 16000))

    def synthesize(self, text, request):
        n = self.rate // 10
        assert request["language"] == "pl"
        return [0.25 * math.sin(i / 5) for i in range(n)], self.rate
'''


def test_runner_speaks_the_sidecar_protocol(catalog, monkeypatch, tmp_path):
    pytest.importorskip("numpy")
    sidecar = tmp_path / "sidecar"
    shutil.copytree(SIDECAR_DIR, sidecar)
    (sidecar / "adapters" / "tone.py").write_text(TONE_ADAPTER, encoding="utf-8")
    monkeypatch.setattr("xelto.engine_catalog.schema.ADAPTERS_DIR", sidecar / "adapters")
    text = manifest(adapter="tone").replace("probe: example_tts", "probe: example_tts\n  options: {rate: 16000}")
    (catalog / "test-engine.yaml").write_text(text, encoding="utf-8")
    register_all()
    cls = tts_backend._REGISTRY["test-engine"]
    monkeypatch.setattr(cls, "venv_python", classmethod(lambda c: Path(sys.executable)))
    monkeypatch.setattr(cls, "sidecar_script", classmethod(lambda c: sidecar / "runner.py"))
    monkeypatch.setattr(cls, "_weights_dir", classmethod(lambda c: None))
    backend = cls()
    try:
        wav = backend.generate("Dzień dobry", language="pl")
    finally:
        backend.shutdown()
    assert tuple(wav.shape) == (1, 1600)
    assert float(wav.abs().max()) == pytest.approx(0.25, abs=0.01)


# ── routes ──────────────────────────────────────────────────────────────────


@pytest.fixture
def client(catalog):
    app = FastAPI()
    app.include_router(catalog_router.router)
    app.dependency_overrides[require_admin] = lambda: None
    app.dependency_overrides[require_desktop] = lambda: None
    register_all()
    return TestClient(app)


def test_list_describes_engines_without_adapter_options(client):
    body = client.get(catalog_router.LIST_ROUTE).json()
    entry = next(e for e in body["engines"] if e["id"] == "chatterbox-multilingual")
    assert entry["origin"] == "shipped" and entry["licence"]["category"] == "commercial"
    assert entry["install"]["installed"] is False
    assert "options" not in entry["runtime"]
    assert "host" in body and "problems" in body


def test_import_validate_and_remove_a_manifest(client, catalog):
    preview = client.post(catalog_router.VALIDATE_ROUTE, json={"manifest": manifest()})
    assert preview.status_code == 200 and preview.json()["manifest"]["id"] == "test-engine"
    assert not (catalog / "test-engine.yaml").exists()

    imported = client.post(catalog_router.IMPORT_ROUTE, json={"manifest": manifest()})
    assert imported.status_code == 200, imported.text
    assert imported.json()["origin"] == "custom"
    assert "test-engine" in tts_backend._REGISTRY

    removed = client.delete(catalog_router.REMOVE_ROUTE.format(engine_id="test-engine"))
    assert removed.status_code == 200
    assert not (catalog / "test-engine.yaml").exists()
    assert "test-engine" not in tts_backend._REGISTRY


def test_import_refuses_invalid_and_shipped_ids(client):
    bad = client.post(catalog_router.IMPORT_ROUTE, json={"manifest": manifest(packages="['-e .']")})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "manifest_invalid"
    taken = client.post(catalog_router.IMPORT_ROUTE,
                        json={"manifest": manifest("chatterbox-multilingual")})
    assert taken.status_code == 409


def test_shipped_manifests_cannot_be_removed(client):
    response = client.delete(catalog_router.REMOVE_ROUTE.format(engine_id="chatterbox-multilingual"))
    assert response.status_code == 404


def test_installed_engine_keeps_its_manifest(client, catalog, monkeypatch):
    client.post(catalog_router.IMPORT_ROUTE, json={"manifest": manifest()})
    monkeypatch.setattr(catalog_router, "_install_status", lambda m: {
        "installed": True, "managed": True, "running": False})
    response = client.delete(catalog_router.REMOVE_ROUTE.format(engine_id="test-engine"))
    assert response.status_code == 409
    assert (catalog / "test-engine.yaml").exists()


def test_catalog_routes_are_admin_only_in_multiuser_mode():
    for method, path in (("GET", catalog_router.LIST_ROUTE), ("POST", catalog_router.IMPORT_ROUTE),
                         ("DELETE", catalog_router.REMOVE_ROUTE), ("POST", catalog_router.VALIDATE_ROUTE)):
        assert classify(method, path)[0] is RouteClass.ADMIN


def test_manifest_writes_admit_a_signed_in_admin():
    from xelto.engine_install import FORK_INSTALL_ROUTES

    assert catalog_router.MANIFEST_WRITE_ROUTES == FORK_INSTALL_ROUTES


# ── Ollama (K5) ─────────────────────────────────────────────────────────────


@pytest.fixture
def fake_ollama(monkeypatch):
    """An Ollama that knows one model and streams a two-layer pull."""
    import json as _json

    import httpx

    from xelto.engine_catalog import ollama

    state = {"models": ["qwen3:14b"], "deleted": [], "pulled": []}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.40.24"})
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": m} for m in state["models"]]})
        if request.url.path == "/api/pull":
            model = _json.loads(request.content)["model"]
            state["pulled"].append(model)
            lines = [{"status": "pulling manifest"},
                     {"status": "pulling a", "digest": "a", "total": 100, "completed": 50},
                     {"status": "pulling b", "digest": "b", "total": 300, "completed": 300},
                     {"status": "success"}]
            state["models"].append(model)
            return httpx.Response(200, content="\n".join(_json.dumps(x) for x in lines).encode())
        if request.url.path == "/api/delete":
            state["deleted"].append(_json.loads(request.content)["model"])
            return httpx.Response(200)
        return httpx.Response(404)

    monkeypatch.setenv(ollama.ENV, "http://ollama:11434")
    monkeypatch.setattr(ollama, "_client", lambda timeout: httpx.Client(
        base_url="http://ollama:11434", transport=httpx.MockTransport(handler)))
    ollama._jobs.clear()
    return state


def test_ollama_tags_match_manifest_models():
    from xelto.engine_catalog.ollama import is_pulled

    assert is_pulled("qwen3:14b", ["qwen3:14b"])
    assert is_pulled("gemma3", ["gemma3:latest"])
    assert not is_pulled("gemma3:12b", ["gemma3:27b"])
    assert is_pulled("SpeakLeash/bielik-11b-v3.0-instruct:Q4_K_M", ["speakleash/bielik-11b-v3.0-instruct:Q4_K_M"])


def test_ollama_is_off_without_the_operator_setting(monkeypatch):
    from xelto.engine_catalog import ollama

    monkeypatch.delenv(ollama.ENV, raising=False)
    assert ollama.service_state()["configured"] is False
    monkeypatch.setenv(ollama.ENV, "http://user:pass@ollama:11434")
    assert ollama.base_url() is None  # credentials in the URL are refused


def test_catalog_lists_ollama_models_and_pulls_only_manifest_models(client, fake_ollama):
    body = client.get(catalog_router.LIST_ROUTE).json()
    assert body["ollama"]["reachable"] is True and body["ollama"]["version"] == "0.40.24"
    qwen = next(e for e in body["engines"] if e["id"] == "qwen3-14b")
    assert qwen["ollama"]["pulled"] is True
    bielik = next(e for e in body["engines"] if e["id"] == "bielik-11b-v3")
    assert bielik["ollama"]["pulled"] is False

    response = client.post(catalog_router.OLLAMA_PULL_ROUTE.format(engine_id="bielik-11b-v3"))
    assert response.status_code == 200
    from xelto.engine_catalog import ollama

    deadline = __import__("time").time() + 5
    while (ollama.job("SpeakLeash/bielik-11b-v3.0-instruct:Q4_K_M") or {}).get("state") == "running":
        assert __import__("time").time() < deadline
        __import__("time").sleep(0.02)
    done = ollama.job("SpeakLeash/bielik-11b-v3.0-instruct:Q4_K_M")
    assert done["state"] == "done" and done["percent"] == 100
    assert fake_ollama["pulled"] == ["SpeakLeash/bielik-11b-v3.0-instruct:Q4_K_M"]

    # Only models a manifest names: a TTS engine id is not an Ollama model.
    assert client.post(catalog_router.OLLAMA_PULL_ROUTE.format(engine_id="chatterbox-multilingual")).status_code == 404
    removed = client.delete(catalog_router.OLLAMA_REMOVE_ROUTE.format(engine_id="qwen3-14b"))
    assert removed.status_code == 200 and fake_ollama["deleted"] == ["qwen3:14b"]


def test_pull_needs_a_configured_ollama(client, monkeypatch):
    from xelto.engine_catalog import ollama

    monkeypatch.delenv(ollama.ENV, raising=False)
    response = client.post(catalog_router.OLLAMA_PULL_ROUTE.format(engine_id="bielik-11b-v3"))
    assert response.status_code == 409


# ── openai-http engines: private network only (decision 2026-12-18) ─────────


@pytest.mark.parametrize("url", [
    "http://localhost:8000/v1", "http://api.localhost/v1", "http://127.0.0.1:8000/v1",
    "http://[::1]:8000/v1", "http://169.254.169.254/latest", "http://0.0.0.0:8000/v1",
    "http://8.8.8.8/v1", "http://user:pw@10.0.0.5/v1", "ftp://10.0.0.5/v1",
])
def test_endpoint_refuses_anything_but_the_private_network(url):
    from xelto.engine_catalog.network import EndpointRefused, check_static

    with pytest.raises(EndpointRefused):
        check_static(url)


@pytest.mark.parametrize("url", ["http://10.0.0.5:8000/v1", "http://192.168.1.20/v1",
                                 "https://172.20.0.3/v1", "http://vllm-tts:8000/v1"])
def test_endpoint_accepts_private_addresses_and_service_names(url):
    from xelto.engine_catalog.network import check_static

    check_static(url)


@pytest.mark.parametrize("resolved, ok", [
    (["172.20.0.7"], True),
    (["93.184.216.34"], False),            # a public name
    (["172.20.0.7", "93.184.216.34"], False),  # one public answer is enough to refuse
    (["127.0.0.1"], False),                # a name that points back at the app
    (["169.254.169.254"], False),
])
def test_endpoint_names_are_checked_where_they_resolve(monkeypatch, resolved, ok):
    import socket

    from xelto.engine_catalog.network import EndpointRefused, check_resolved

    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, **kw: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port)) for ip in resolved])
    if ok:
        check_resolved("http://tts-server:8000/v1/audio/speech")
    else:
        with pytest.raises(EndpointRefused):
            check_resolved("http://tts-server:8000/v1/audio/speech")


def http_manifest(base_url="http://tts-server:8000/v1", extra=""):
    return textwrap.dedent(f"""\
        schema: 1
        id: http-tts
        kind: tts
        name: Server TTS
        summary: {{en: On another server., pl: Na innym serwerze.}}
        homepage: https://example.org/engine
        license: {{id: Apache-2.0, commercial: true, url: https://example.org/licence}}
        languages: [en]
        runtime: {{type: openai-http, base_url: "{base_url}", model: tts-1, voice: alloy, sample_rate: 24000}}
        """) + extra


def test_openai_http_manifest_rules():
    read_manifest(http_manifest())
    with pytest.raises(ValueError, match="private network"):
        read_manifest(http_manifest("https://api.openai.com/v1".replace("api.openai.com", "8.8.4.4")))
    with pytest.raises(ValueError, match="cannot clone"):
        read_manifest(http_manifest(extra="capabilities: {cloning: true}\n"))
    with pytest.raises(ValueError, match="kind: tts"):
        read_manifest(http_manifest().replace("kind: tts", "kind: asr"))


def test_openai_http_engine_speaks_through_the_server(catalog, monkeypatch):
    import io
    import wave

    import httpx

    from xelto.engine_catalog import openai_tts

    (catalog / "http-tts.yaml").write_text(http_manifest(), encoding="utf-8")
    register_all()
    cls = tts_backend.get_backend_class("http-tts")
    assert cls.is_available() == (True, "ready") and cls.supports_cloning is False
    assert "http-tts" not in sidecar_install.SPECS  # nothing to install

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        out.writeframes(b"\x00\x10" * 1600)
    sent = {}

    def handler(request):
        sent["url"] = str(request.url)
        sent["body"] = __import__("json").loads(request.content)
        return httpx.Response(200, content=buffer.getvalue())

    real_client = httpx.Client
    monkeypatch.setattr(openai_tts, "check_resolved", lambda url: None)
    monkeypatch.setattr(httpx, "Client", lambda **kw: real_client(
        transport=httpx.MockTransport(handler), **{k: v for k, v in kw.items() if k != "transport"}))
    wav = cls().generate("Hello", language="en")
    assert sent["url"] == "http://tts-server:8000/v1/audio/speech"
    assert sent["body"] == {"model": "tts-1", "input": "Hello", "response_format": "wav",
                            "speed": 1.0, "voice": "alloy"}
    assert tuple(wav.shape) == (1, 2400)  # 0.1 s resampled from 16 kHz to 24 kHz


def test_openai_http_engine_refuses_a_public_resolution(catalog, monkeypatch):
    import socket

    (catalog / "http-tts.yaml").write_text(http_manifest(), encoding="utf-8")
    register_all()
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, **kw: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))])
    with pytest.raises(RuntimeError, match="private network"):
        tts_backend.get_backend_class("http-tts")().generate("Hello", language="en")
