"""Smoke test for the FastAPI health endpoint."""

from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_health_check():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] in {"ok", "degraded"}
    assert data["app"] == "LexLoom API"
    # The custom-changes corpus adds ten RBI/IT Act/consumer provisions.
    assert data["dependencies"]["qdrant"]["legal_collection_points"] == 167
