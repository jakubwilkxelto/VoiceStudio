"""Workflow libraries kept on the server, per user (fork G3): /api/xelto/workflows."""
import pytest

from .conftest import CSRF, new_client, sign_in

URL = "/api/xelto/workflows"


def _library(name: str = "Intro") -> dict:
    return {"activeId": "w1", "documents": [{"id": "w1", "name": name, "steps": [],
                                             "connections": []}]}


@pytest.fixture
def alice(gated_app, idp):
    with new_client(gated_app) as client:
        sign_in(client, idp, idp.alice)
        yield client


@pytest.fixture
def bob(gated_app, idp):
    idp.bob = idp.add_user("bob", "voicestudio-user")
    with new_client(gated_app) as client:
        sign_in(client, idp, idp.bob)
        yield client


def test_signed_out_is_refused(client):
    assert client.get(URL).status_code == 401
    assert client.put(URL, json={"library": _library(), "base_revision": 0},
                      headers=CSRF).status_code == 401


def test_empty_until_saved_then_round_trips(alice):
    res = alice.get(URL)
    assert res.status_code == 200
    assert res.json() == {"library": None, "revision": 0}
    assert res.headers["cache-control"] == "no-store"

    saved = alice.put(URL, json={"library": _library(), "base_revision": 0}, headers=CSRF)
    assert saved.status_code == 200 and saved.json() == {"revision": 1}
    assert alice.get(URL).json() == {"library": _library(), "revision": 1}


def test_put_needs_csrf(alice):
    res = alice.put(URL, json={"library": _library(), "base_revision": 0})
    assert res.status_code == 403
    assert alice.get(URL).json()["revision"] == 0


def test_each_user_sees_only_their_own(alice, bob):
    alice.put(URL, json={"library": _library("Alice's"), "base_revision": 0}, headers=CSRF)
    assert bob.get(URL).json() == {"library": None, "revision": 0}
    bob.put(URL, json={"library": _library("Bob's"), "base_revision": 0}, headers=CSRF)
    assert alice.get(URL).json()["library"]["documents"][0]["name"] == "Alice's"
    assert bob.get(URL).json()["library"]["documents"][0]["name"] == "Bob's"


def test_stale_tab_gets_the_current_copy_instead_of_overwriting(alice):
    alice.put(URL, json={"library": _library("first"), "base_revision": 0}, headers=CSRF)
    alice.put(URL, json={"library": _library("second"), "base_revision": 1}, headers=CSRF)

    stale = alice.put(URL, json={"library": _library("stale"), "base_revision": 1}, headers=CSRF)
    assert stale.status_code == 409
    assert stale.json() == {"library": _library("second"), "revision": 2}
    assert alice.get(URL).json()["library"]["documents"][0]["name"] == "second"


@pytest.mark.parametrize("body", [
    {"library": _library()},                                    # no base_revision
    {"library": {"documents": "x"}, "base_revision": 0},
    {"library": [], "base_revision": 0},
    {"library": _library(), "base_revision": -1},
    {"library": _library(), "base_revision": True},
    [],
])
def test_malformed_body_is_refused(alice, body):
    assert alice.put(URL, json=body, headers=CSRF).status_code == 422


def test_body_over_limit_is_refused(alice):
    huge = _library("x" * (1024 * 1024))
    assert alice.put(URL, json={"library": huge, "base_revision": 0},
                     headers=CSRF).status_code == 413
    assert alice.get(URL).json()["revision"] == 0


def test_bearer_token_user_has_their_own_library(gated_app, idp):
    token = idp.access_token(idp.alice)
    with new_client(gated_app, headers={"authorization": f"Bearer {token}"}) as api:
        # No cookie, so no CSRF marker is needed.
        assert api.put(URL, json={"library": _library(), "base_revision": 0}).status_code == 200
        assert api.get(URL).json()["revision"] == 1


def test_master_key_has_no_personal_library(multiuser_env, db_path, idp):
    from xelto import install

    from .conftest import build_app

    multiuser_env.setenv("OMNIVOICE_API_KEY", "m" * 40)
    multiuser_env.setenv("OMNIVOICE_MULTIUSER_ALLOW_MASTER_KEY", "1")
    app = build_app()
    install(app, oidc_transport=idp.transport)
    with new_client(app, headers={"authorization": "Bearer " + "m" * 40}) as client:
        assert client.get(URL).status_code == 403


def test_unknown_path_and_method(alice):
    assert alice.get("/api/xelto/nothing").status_code == 404
    assert alice.post(URL, json={}, headers=CSRF).status_code == 405
