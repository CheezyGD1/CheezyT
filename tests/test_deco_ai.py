from fastapi.testclient import TestClient

from backend.app import app

client = TestClient(app)


def test_deco_health_reports_unconfigured(monkeypatch):
    monkeypatch.delenv("CLOUDFLARE_DECO_AI_URL", raising=False)
    monkeypatch.delenv("DECO_AI_SHARED_SECRET", raising=False)
    response = client.get("/api/deco/health")
    assert response.status_code == 200
    assert response.json()["configured"] is False


def test_deco_plan_requires_cloudflare_configuration(monkeypatch):
    monkeypatch.delenv("CLOUDFLARE_DECO_AI_URL", raising=False)
    monkeypatch.delenv("DECO_AI_SHARED_SECRET", raising=False)
    response = client.post("/api/deco/plan", json={
        "level_description": "Neon city",
        "available_objects": [{"object_id": 1, "name": "Block", "category": "block"}],
    })
    assert response.status_code == 503
