from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app import app
from backend.mcp_routes import checked_url
from fastapi import HTTPException
import pytest
from backend.db import SessionLocal, User, Conversation

def create_account(client, username):
    token = client.get("/api/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/auth/register",
        headers={"X-CSRF-Token": token},
        json={"username": username, "password": "correct-horse-42", "email": username + "@example.com"},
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
        json={"username": "csrf_" + uuid4().hex[:8], "password": "correct-horse-42", "email": uuid4().hex[:8] + "@example.com"},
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


def test_password_recovery_response_does_not_disclose_accounts():
    client = TestClient(app)
    token = client.get("/api/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/auth/forgot-password",
        headers={"X-CSRF-Token": token},
        json={"email": "not-registered@example.com"},
    )
    assert response.status_code == 200
    assert "If that address belongs" in response.json()["message"]


def test_invalid_password_reset_token_is_rejected():
    client = TestClient(app)
    token = client.get("/api/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/auth/reset-password",
        headers={"X-CSRF-Token": token},
        json={"token": "not-a-real-reset-token-123456789", "password": "a-new-secure-password"},
    )
    assert response.status_code == 400


def test_billing_status_is_account_scoped_and_defaults_to_free():
    client = TestClient(app)
    create_account(client, "billing_" + uuid4().hex[:8])
    response = client.get("/api/billing/status")
    assert response.status_code == 200
    assert response.json()["plan"] == "free"


def test_mcp_url_rejects_local_and_private_targets():
    for url in (
        "http://example.com/mcp",
        "https://localhost/mcp",
        "https://127.0.0.1/mcp",
        "https://10.0.0.5/mcp",
        "https://169.254.169.254/latest/meta-data",
        "https://example.com:8443/mcp",
    ):
        with pytest.raises(HTTPException):
            checked_url(url)


def test_mcp_remains_disabled_without_gateway(monkeypatch):
    monkeypatch.setenv("MCP_ENABLED", "false")
    monkeypatch.setenv("MCP_EGRESS_GUARD", "false")
    monkeypatch.delenv("MCP_EGRESS_PROXY", raising=False)
    client = TestClient(app)
    create_account(client, "mcp_locked_" + uuid4().hex[:8])
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/mcp/tools",
        headers={"X-CSRF-Token": csrf},
        json={"url": "https://8.8.8.8/mcp"},
    )
    assert response.status_code == 503
    assert "disabled" in response.json()["detail"].lower()
