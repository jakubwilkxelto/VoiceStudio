"""A signed-in administrator installs engines from the UI (fork plan D3)."""
import pytest
from fastapi import Depends, Request

from api.dependencies import require_admin, require_desktop
from core.auth import is_loopback
from xelto import install
from xelto.engine_install import ADMIN_INSTALL_ROUTES
from xelto.policy import RouteClass, classify

from .conftest import CSRF, build_app, new_client, sign_in


def _engine_app():
    app = build_app()

    @app.post("/engines/sidecar/{engine_id}/install",
              dependencies=[Depends(require_admin), Depends(require_desktop)])
    def install_sidecar(engine_id: str):
        return {"status": "started", "engine": engine_id}

    @app.get("/engines/sidecar/{engine_id}/install/status",
             dependencies=[Depends(require_admin)])
    def sidecar_status(engine_id: str, request: Request):
        return {"engine_id": engine_id, "job": None,
                "install_allowed": bool(request.client and is_loopback(request.client.host))}

    @app.post("/engines/audiocpp/runtime/install",
              dependencies=[Depends(require_admin), Depends(require_desktop)])
    def install_audiocpp():
        return {"state": "running"}

    @app.get("/engines/audiocpp/runtime/install/status", dependencies=[Depends(require_admin)])
    def audiocpp_status(request: Request):
        return {"state": "idle",
                "install_allowed": bool(request.client and is_loopback(request.client.host))}

    # Desktop-only since upstream v0.6.1 (#4749).
    @app.delete("/engines/sidecar/{engine_id}/install",
                dependencies=[Depends(require_admin), Depends(require_desktop)])
    def uninstall_sidecar(engine_id: str):
        return {"status": "removed"}

    @app.post("/engines/translation/argos/packs/install",
              dependencies=[Depends(require_admin), Depends(require_desktop)])
    def install_argos():
        return {"status": "started"}

    @app.post("/engines/translation/{engine_id}/install",
              dependencies=[Depends(require_admin), Depends(require_desktop)])
    def install_translator(engine_id: str):
        return {"status": "started"}

    @app.delete("/engines/translation/{engine_id}",
                dependencies=[Depends(require_admin), Depends(require_desktop)])
    def uninstall_translator(engine_id: str):
        return {"status": "removed"}

    # Another desktop-only route: the override must not open it.
    @app.post("/cloud-sync/push", dependencies=[Depends(require_admin), Depends(require_desktop)])
    def cloud_push():
        return {"ok": True}

    return app


@pytest.fixture
def engine_app(multiuser_env, db_path, idp):
    app = _engine_app()
    install(app, oidc_transport=idp.transport)
    return app


@pytest.fixture
def signed_in(engine_app, idp):
    clients = []

    def as_user(user):
        client = new_client(engine_app).__enter__()
        clients.append(client)
        sign_in(client, idp, user)
        return client

    yield as_user
    for client in clients:
        client.__exit__(None, None, None)


def test_policy_classes():
    assert classify("POST", "/engines/sidecar/{engine_id}/install")[0] is RouteClass.ADMIN
    assert classify("POST", "/engines/audiocpp/runtime/install")[0] is RouteClass.ADMIN
    assert classify("POST", "/engines/sonitranslate/dub")[0] is RouteClass.DISABLED


def test_admin_installs_engines(signed_in, idp):
    admin = signed_in(idp.admin)
    res = admin.post("/engines/sidecar/cosyvoice/install", headers=CSRF)
    assert res.status_code == 200, res.text
    assert res.json() == {"status": "started", "engine": "cosyvoice"}
    assert admin.post("/engines/audiocpp/runtime/install", headers=CSRF).status_code == 200


def test_user_cannot_install(signed_in, idp):
    alice = signed_in(idp.alice)
    res = alice.post("/engines/sidecar/cosyvoice/install", headers=CSRF)
    assert res.status_code == 403
    assert res.json() == {"detail": "admin role required"}


V061_ROUTES = [
    ("DELETE", "/engines/sidecar/cosyvoice/install"),
    ("POST", "/engines/translation/argos/packs/install"),
    ("POST", "/engines/translation/argos/install"),
    ("DELETE", "/engines/translation/argos"),
]


@pytest.mark.parametrize("method,path", V061_ROUTES)
def test_only_an_admin_manages_engines_upstream_made_desktop_only(signed_in, idp, method, path):
    assert signed_in(idp.admin).request(method, path, headers=CSRF).status_code == 200
    res = signed_in(idp.alice).request(method, path, headers=CSRF)
    assert res.status_code == 403
    assert res.json() == {"detail": "admin role required"}


def test_every_upstream_desktop_only_engine_route_is_reviewed():
    """A new desktop-only /engines route must be admitted here on purpose."""
    from api.routers.engines import router

    gated = {
        route.path for route in router.routes
        if any(dep.dependency is require_desktop for dep in getattr(route, "dependencies", []))
    }
    assert gated == ADMIN_INSTALL_ROUTES


def test_status_reports_install_allowed_to_admin(signed_in, idp):
    admin = signed_in(idp.admin)
    res = admin.get("/engines/sidecar/cosyvoice/install/status")
    assert res.status_code == 200
    assert res.json() == {"engine_id": "cosyvoice", "job": None, "install_allowed": True}
    assert int(res.headers["content-length"]) == len(res.content)
    assert admin.get("/engines/audiocpp/runtime/install/status").json()["install_allowed"] is True


def test_other_desktop_routes_stay_closed(signed_in, idp):
    admin = signed_in(idp.admin)
    res = admin.post("/cloud-sync/push", headers=CSRF)
    assert res.status_code == 403
    assert res.json() == {"detail": "desktop origin required"}


def test_only_an_admin_reads_and_changes_the_engine_catalog(signed_in, idp):
    """Fork plan K4: the catalog is the admin's; importing a manifest passes the
    desktop-only gate for a signed-in admin and nobody else."""
    admin = signed_in(idp.admin)
    alice = signed_in(idp.alice)
    assert admin.get("/xelto/engine-catalog").status_code == 200
    assert alice.get("/xelto/engine-catalog").status_code == 403
    body = {"manifest": "id: [not valid"}
    # 422 is the manifest check: the admin got past require_desktop.
    assert admin.post("/xelto/engine-catalog/manifests", json=body, headers=CSRF).status_code == 422
    assert alice.post("/xelto/engine-catalog/manifests", json=body, headers=CSRF).status_code == 403
    assert alice.delete("/xelto/engine-catalog/manifests/x", headers=CSRF).status_code == 403
