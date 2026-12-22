from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app import app
from backend.db import SessionLocal, User, Conversation

def create_account(client, username):
    token = client.get("/api/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/auth/register",
        headers={"X-CSRF-Token": token},
        json={"username": username, "password": "correct-horse-42"},
    )
    assert response.status_code == 200, response.text
    return response.json()["user"]

def test_registration_creates_session_and_empty_cloud_history():
    client = TestClient(app)
    username = "user_" + uuid4().hex[:12]
    user = create_account(client, username)
    assert user["username"] == username
    assert client.get("/api/auth/me").json()["user"]["id"] == user["id"]
    assert client.get("/api/conversations").json()["conversations"] == []

def test_registration_requires_csrf():
    client = TestClient(app)
    client.get("/api/auth/csrf")
    response = client.post(
        "/api/auth/register",
        json={"username": "csrf_" + uuid4().hex[:8], "password": "correct-horse-42"},
    )
    assert response.status_code == 403

def test_conversations_are_isolated_between_accounts():
    first_client = TestClient(app)
    first_username = "first_" + uuid4().hex[:8]
    first_user = create_account(first_client, first_username)
    conversation_id = str(uuid4())
    with SessionLocal() as db:
        db.add(Conversation(id=conversation_id, user_id=first_user["id"], title="Private chat"))
        db.commit()

    second_client = TestClient(app)
    create_account(second_client, "second_" + uuid4().hex[:8])
    response = second_client.get("/api/conversations/" + conversation_id)
    assert response.status_code == 404


def test_google_signin_config_endpoint_is_public_and_secret_free():
    client = TestClient(app)
    response = client.get("/api/auth/google/config")
    assert response.status_code == 200
    data = response.json()
    assert set(data) == {"enabled", "client_id"}
    assert isinstance(data["enabled"], bool)
    assert data["client_id"] is None or isinstance(data["client_id"], str)
