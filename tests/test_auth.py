"""Required-mode authentication tests use fresh databases, never live accounts."""
from concurrent.futures import ThreadPoolExecutor
import time

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import pytest

from src.annotations import AnnotationStore, create_annotation_router
from src.auth import (AuthStore, AuthenticationMiddleware, SESSION_COOKIE, UpdateUser,
                      create_auth_router, password_hash, password_matches)


ORIGIN = "http://127.0.0.1"
PASSWORD = "fixture-only long password 123!"


def application(tmp_path, *, enabled=True, store=None):
    store = store or AuthStore(tmp_path / "auth.sqlite3")
    app = FastAPI()
    app.add_middleware(AuthenticationMiddleware, store=store, enabled=enabled)
    app.include_router(create_auth_router(store=store, enabled=enabled))
    app.include_router(create_annotation_router(AnnotationStore(tmp_path / "annotations.sqlite3")))

    @app.get("/api/health")
    def health():
        return {"status": "OPERATIONAL"}

    @app.get("/api/status")
    def status():
        return {"private_research_data": True}

    for route in ("/api/predict", "/api/simulate-step", "/api/reset", "/api/daemon/start", "/api/integrations/fhir/research-export"):
        app.add_api_route(route, lambda: {"executed": True}, methods=["POST"])
    return app, store


def client_for(app, *, host="127.0.0.1"):
    return TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, client=(host, 40000))


def setup(client):
    response = client.post("/api/auth/setup", json={"username": "Admin", "password": PASSWORD})
    assert response.status_code == 201, response.text
    session = response.json()
    client.headers["X-CSRF-Token"] = session["csrf_token"]
    return session


def login_as(app, store, role):
    username = role + "-account"
    user = store.create_user(username, PASSWORD, role)
    client = client_for(app)
    response = client.post("/api/auth/login", json={"username": username, "password": PASSWORD})
    assert response.status_code == 200
    client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
    return client, user


def annotation(**updates):
    return {"sample_id": "sample-1", "patient_id": "patient-1", "hospital_id": "site-1",
            "source": "synthetic", "split": "train", "disease": "breast_cancer",
            "reference_label": 1, "review_status": "draft", "reference_standard": "simulation", **updates}


def test_passwords_are_salted_and_verified_without_plaintext_storage():
    first, second = password_hash(PASSWORD), password_hash(PASSWORD)
    assert first != second and PASSWORD not in first
    assert password_matches(PASSWORD, first)
    assert not password_matches("another fixture password", first)
    assert not password_matches(PASSWORD, "unsupported$format")


def test_local_first_setup_cookie_and_private_api(tmp_path):
    app, store = application(tmp_path)
    with client_for(app) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/status").status_code == 401
        assert client.get("/api/auth/session").json()["setup_required"] is True
        session = setup(client)
        assert session["user"]["username"] == "admin"
        assert session["user"]["role"] == "admin"
        assert session["authenticated"] is True and session["setup_required"] is False
        assert client.get("/api/status").status_code == 200
        assert client.post("/api/auth/setup", json={"username": "another", "password": PASSWORD}).status_code == 409
        with store.connect() as conn:
            row = conn.execute("SELECT * FROM auth_users").fetchone()
            assert row["password_hash"].startswith("scrypt$")
            assert PASSWORD not in str(dict(row))
        # A fresh session response never returns the opaque session-cookie value.
        assert client.cookies.get(SESSION_COOKIE) not in str(client.get("/api/auth/session").json())


def test_session_cookie_is_http_only_strict_and_secure_for_https(tmp_path):
    app, _ = application(tmp_path)
    with TestClient(app, base_url="https://127.0.0.1", headers={"Origin": "https://127.0.0.1"}, client=("127.0.0.1", 40000)) as client:
        response = client.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD})
        cookie = response.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=strict" in cookie and "secure" in cookie
        assert "domain=" not in cookie


def test_setup_and_session_reject_hostile_origins_and_remote_claiming(tmp_path):
    app, _ = application(tmp_path)
    with client_for(app, host="192.0.2.25") as remote:
        assert remote.post("/api/auth/setup", json={"username": "admin", "password": PASSWORD}).status_code == 403
    with client_for(app) as client:
        body = {"username": "admin", "password": PASSWORD}
        assert client.post("/api/auth/setup", json=body, headers={"Origin": "https://attacker.example"}).status_code == 403
        assert client.get("/api/auth/session", headers={"Origin": "http://localhost:9009"}).status_code == 403
        client.headers.pop("Origin")
        assert client.post("/api/auth/setup", json=body).status_code == 403
    with TestClient(app, base_url="http://attacker.example", headers={"Origin": "http://attacker.example"}, client=("127.0.0.1", 40000)) as rebound:
        assert rebound.post("/api/auth/setup", json=body).status_code == 403


def test_initial_setup_is_atomic_between_concurrent_requests(tmp_path):
    store = AuthStore(tmp_path / "auth.sqlite3")
    def attempt(username):
        try:
            return store.create_user(username, PASSWORD, "admin", first_admin=True)
        except HTTPException as error:
            return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, ["first-admin", "second-admin"]))
    assert sum(isinstance(value, dict) for value in results) == 1
    assert 409 in results and store.list_users()["total"] == 1


def test_csrf_logout_and_expiry_revoke_sessions(tmp_path):
    app, store = application(tmp_path)
    with client_for(app) as client:
        session = setup(client)
        token = client.cookies.get(SESSION_COOKIE)
        assert client.post("/api/reset", headers={"X-CSRF-Token": ""}).status_code == 403
        assert client.post("/api/reset", headers={"X-CSRF-Token": "wrong-token"}).status_code == 403
        assert client.post("/api/reset").status_code == 200
        assert client.post("/api/auth/logout").status_code == 200
        assert store.session(token) is None
        client.cookies.set(SESSION_COOKIE, token, domain="127.0.0.1", path="/")
        assert client.get("/api/status").status_code == 401
        response = client.post("/api/auth/login", json={"username": "admin", "password": PASSWORD})
        assert response.status_code == 200
        token = client.cookies.get(SESSION_COOKIE)
        with store.connect() as conn:
            session_row = conn.execute("SELECT token_hash FROM auth_sessions").fetchone()
            assert session_row["token_hash"] != token and len(session_row["token_hash"]) == 64
            conn.execute("UPDATE auth_sessions SET expires_at=?", (time.time() - 1,))
        assert client.get("/api/status").status_code == 401


def test_persistent_login_limit_precedes_further_hashing(tmp_path):
    app, store = application(tmp_path)
    with client_for(app) as client:
        setup(client)
        for _ in range(8):
            assert client.post("/api/auth/login", json={"username": "unknown-user", "password": PASSWORD}).status_code == 401
        response = client.post("/api/auth/login", json={"username": "unknown-user", "password": PASSWORD})
        assert response.status_code == 429 and response.headers["retry-after"] == "900"
        # Lockouts persist when the process reopens the same account database.
        with pytest.raises(HTTPException) as exc:
            AuthStore(store.path).login("unknown-user", PASSWORD, "127.0.0.1")
        assert exc.value.status_code == 429


@pytest.mark.parametrize("role,can_predict,can_train", [("viewer", False, False), ("researcher", True, True), ("reviewer", True, False)])
def test_roles_block_unauthorized_actions(tmp_path, role, can_predict, can_train):
    app, store = application(tmp_path)
    with client_for(app) as admin:
        setup(admin)
    client, _ = login_as(app, store, role)
    with client:
        assert client.get("/api/status").status_code == 200
        assert client.post("/api/predict").status_code == (200 if can_predict else 403)
        assert client.post("/api/simulate-step").status_code == (200 if can_train else 403)
        assert client.post("/api/reset").status_code == 403
        assert client.post("/api/daemon/start").status_code == 403
        assert client.get("/api/auth/users").status_code == 403
        assert client.get("/api/annotations/export").status_code == 403
        assert client.post("/api/integrations/fhir/research-export").status_code == (200 if can_predict else 403)


def test_annotation_review_identity_cannot_be_forged_and_drafts_cannot_bypass_review(tmp_path):
    app, store = application(tmp_path)
    with client_for(app) as admin:
        setup(admin)
        researcher, researcher_user = login_as(app, store, "researcher")
        reviewer, reviewer_user = login_as(app, store, "reviewer")
        with researcher, reviewer:
            assert researcher.post("/api/annotations", json=annotation(review_status="reviewed")).status_code == 403
            assert researcher.post("/api/annotations", json=annotation(created_by={"username": "forged"})).status_code == 422
            response = researcher.post("/api/annotations", json=annotation())
            assert response.status_code == 201
            record = response.json()
            assert record["created_by"]["id"] == researcher_user["id"]
            assert record["reviewer_authenticated"] is False
            url = "/api/annotations/" + record["id"]
            response = reviewer.put(url, json={**annotation(review_status="reviewed"), "revision": 1})
            assert response.status_code == 200
            reviewed = response.json()
            assert reviewed["reviewed_by"]["id"] == reviewer_user["id"]
            assert reviewed["reviewer_authenticated"] is True
            assert researcher.put(url, json={**annotation(), "revision": 2}).status_code == 403
            assert reviewer.delete(url + "?revision=2").status_code == 403
            history = reviewer.get(url + "/history").json()["items"]
            assert history[-1]["actor"]["id"] == reviewer_user["id"]
            export = admin.get("/api/annotations/export").json()
            assert export["reviewer_authenticated"] is True and export["authenticated_review_count"] == 1


def test_admin_account_changes_revoke_target_sessions_and_preserve_last_admin(tmp_path):
    app, store = application(tmp_path)
    with client_for(app) as admin:
        admin_state = setup(admin)
        response = admin.post("/api/auth/users", json={"username": "new-researcher", "password": PASSWORD, "role": "researcher"})
        assert response.status_code == 201 and "password_hash" not in response.json()
        target = response.json()
        with client_for(app) as other:
            assert other.post("/api/auth/login", json={"username": target["username"], "password": PASSWORD}).status_code == 200
            assert other.get("/api/status").status_code == 200
            response = admin.patch(f"/api/auth/users/{target['id']}", json={"revision": 1, "active": False})
            assert response.status_code == 200
            assert other.get("/api/status").status_code == 401
        assert admin.patch(f"/api/auth/users/{admin_state['user']['id']}", json={"revision": 1, "role": "viewer"}).status_code == 409
        assert admin.get("/api/auth/users").json()["total"] == 2


def test_session_survives_store_reopen_and_disabled_mode_is_explicit(tmp_path):
    app, store = application(tmp_path)
    with client_for(app) as client:
        setup(client)
        token = client.cookies.get(SESSION_COOKIE)
        assert AuthStore(store.path).session(token)["user"]["username"] == "admin"
    disabled_app, _ = application(tmp_path, enabled=False)
    with client_for(disabled_app) as client:
        state = client.get("/api/auth/session").json()
        assert state["authenticated"] is True and state["auth_enabled"] is False
        assert state["user"]["authenticated"] is False
        assert client.post("/api/reset").status_code == 200


def test_password_rotation_revokes_all_old_sessions_and_rotates_csrf(tmp_path):
    app, store = application(tmp_path)
    with client_for(app) as first, client_for(app) as second:
        initial = setup(first)
        assert second.post("/api/auth/login", json={"username": "admin", "password": PASSWORD}).status_code == 200
        old_first, old_second = first.cookies.get(SESSION_COOKIE), second.cookies.get(SESSION_COOKIE)
        assert first.post("/api/auth/password", json={"old_password": "incorrect old password", "new_password": "new fixture password 123!"}).status_code == 400
        response = first.post("/api/auth/password", json={"old_password": PASSWORD, "new_password": "new fixture password 123!"})
        assert response.status_code == 200
        assert response.json()["csrf_token"] != initial["csrf_token"]
        assert store.session(old_first) is None and store.session(old_second) is None
        assert second.get("/api/status").status_code == 401
        assert first.get("/api/status").status_code == 200
        assert second.post("/api/auth/login", json={"username": "admin", "password": PASSWORD}).status_code == 401
        assert second.post("/api/auth/login", json={"username": "admin", "password": "new fixture password 123!"}).status_code == 200


def test_stale_verified_password_cannot_create_session_after_password_rotation(tmp_path, monkeypatch):
    from src import auth
    store = AuthStore(tmp_path / "auth.sqlite3")
    user = store.create_user("researcher", PASSWORD, "researcher")
    verify = auth.password_matches
    def rotate_during_verification(password, stored):
        valid = verify(password, stored)
        with store.connect() as conn:
            conn.execute("UPDATE auth_users SET password_hash=? WHERE id=?", ("changed-concurrently", user["id"]))
        return valid
    monkeypatch.setattr(auth, "password_matches", rotate_during_verification)
    with pytest.raises(HTTPException) as exc:
        store.login("researcher", PASSWORD, "127.0.0.1")
    assert exc.value.status_code == 401
    with store.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM auth_sessions").fetchone()[0] == 0


def test_annotation_store_enforces_draft_role_inside_transaction(tmp_path):
    from src.annotations import AnnotationInput
    store = AnnotationStore(tmp_path / "annotations.sqlite3")
    researcher = {"id": "r1", "username": "researcher", "role": "researcher", "authenticated": True}
    reviewer = {"id": "r2", "username": "reviewer", "role": "reviewer", "authenticated": True}
    draft = store.save(AnnotationInput(**annotation()), actor=researcher)
    reviewed = store.save(AnnotationInput(**annotation(review_status="reviewed")), draft["id"], 1, actor=reviewer)
    with pytest.raises(HTTPException) as exc:
        store.save(AnnotationInput(**annotation()), draft["id"], reviewed["revision"], actor=researcher)
    assert exc.value.status_code == 403
    assert store.get(draft["id"])["reviewed_by"]["id"] == "r2"
