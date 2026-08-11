# Import all necessary dependencies
import pytest

from main_endpoints import app
from routers.sessions import get_db as sessions_get_db
from routers.auth import get_current_user
from tests.utils import TestingSessionLocal, client, override_get_db, test_user


# route both routers' get_db dependency at the test SQLite db, and stub
# get_current_user so every request in this file is authenticated as
# test_user without going through Firebase
app.dependency_overrides[sessions_get_db] = override_get_db


@pytest.fixture
def auth_headers(test_user):
    app.dependency_overrides[get_current_user] = lambda: {
        "username": test_user.username,
        "id": test_user.id,
        "user_role": "user",
    }
    yield {"Authorization": "Bearer fake-token"}
    del app.dependency_overrides[get_current_user]


def test_create_session(auth_headers):
    resp = client.post(
        "/sessions/create-session", json={"title": "my chat"}, headers=auth_headers
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["title"] == "my chat"
    assert "id" in body


def test_create_session_default_title(auth_headers):
    resp = client.post("/sessions/create-session", json={}, headers=auth_headers)
    assert resp.status_code == 201
    assert resp.json()["title"] == "New chat"


def test_get_all_sessions_only_returns_own(auth_headers, test_user):
    client.post("/sessions/create-session", json={"title": "chat A"}, headers=auth_headers)
    client.post("/sessions/create-session", json={"title": "chat B"}, headers=auth_headers)

    resp = client.get("/sessions/", headers=auth_headers)
    assert resp.status_code == 200
    titles = {s["title"] for s in resp.json()}
    assert {"chat A", "chat B"} <= titles
    assert all(s["user"] == test_user.id for s in resp.json())


def test_get_single_session(auth_headers):
    created = client.post(
        "/sessions/create-session", json={"title": "single"}, headers=auth_headers
    ).json()

    resp = client.get(f"/sessions/{created['id']}", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["title"] == "single"


def test_get_single_session_not_found(auth_headers):
    resp = client.get("/sessions/999999", headers=auth_headers)
    assert resp.status_code == 404


def test_delete_session(auth_headers):
    created = client.post(
        "/sessions/create-session", json={"title": "to delete"}, headers=auth_headers
    ).json()

    resp = client.delete(f"/sessions/{created['id']}", headers=auth_headers)
    assert resp.status_code == 204

    resp = client.get(f"/sessions/{created['id']}", headers=auth_headers)
    assert resp.status_code == 404


def test_delete_session_not_found(auth_headers):
    resp = client.delete("/sessions/999999", headers=auth_headers)
    assert resp.status_code == 404


def test_add_and_get_messages(auth_headers):
    created = client.post(
        "/sessions/create-session", json={"title": "with messages"}, headers=auth_headers
    ).json()
    session_id = created["id"]

    resp = client.post(
        f"/sessions/{session_id}/messages",
        json={"role": "user", "content": "hello"},
        headers=auth_headers,
    )
    assert resp.status_code == 201
    assert resp.json()["content"] == "hello"

    client.post(
        f"/sessions/{session_id}/messages",
        json={"role": "assistant", "content": "hi there"},
        headers=auth_headers,
    )

    resp = client.get(f"/sessions/{session_id}/messages", headers=auth_headers)
    assert resp.status_code == 200
    messages = resp.json()
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert [m["content"] for m in messages] == ["hello", "hi there"]


def test_add_message_to_missing_session_404s(auth_headers):
    resp = client.post(
        "/sessions/999999/messages",
        json={"role": "user", "content": "hello"},
        headers=auth_headers,
    )
    assert resp.status_code == 404


def test_deleting_session_cascades_messages(auth_headers):
    created = client.post(
        "/sessions/create-session", json={"title": "cascade test"}, headers=auth_headers
    ).json()
    session_id = created["id"]
    client.post(
        f"/sessions/{session_id}/messages",
        json={"role": "user", "content": "hello"},
        headers=auth_headers,
    )

    client.delete(f"/sessions/{session_id}", headers=auth_headers)

    db = TestingSessionLocal()
    from models.models import Messages

    remaining = db.query(Messages).filter(Messages.session_id == session_id).all()
    assert remaining == []


def test_sessions_require_authentication():
    # No get_current_user override active here -- FastAPI's real dependency
    # runs and must reject a request with no bearer token.
    resp = client.get("/sessions/")
    assert resp.status_code == 401


def test_cannot_access_another_users_session(auth_headers, test_user):
    created = client.post(
        "/sessions/create-session", json={"title": "user A's chat"}, headers=auth_headers
    ).json()

    # switch the authenticated identity to a different user id
    app.dependency_overrides[get_current_user] = lambda: {
        "username": "otheruser",
        "id": test_user.id + 1,
        "user_role": "user",
    }
    try:
        resp = client.get(f"/sessions/{created['id']}", headers=auth_headers)
        assert resp.status_code == 404

        resp = client.delete(f"/sessions/{created['id']}", headers=auth_headers)
        assert resp.status_code == 404
    finally:
        app.dependency_overrides[get_current_user] = lambda: {
            "username": test_user.username,
            "id": test_user.id,
            "user_role": "user",
        }
