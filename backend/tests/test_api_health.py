"""
Tests for GET /health/db (app/api/routes_health.py).

Same dependency-override pattern as test_api_schema.py: override
get_engine with a controlled SQLite engine so no real infra is needed,
for the connected case, and with a deliberately unreachable Postgres
engine for the disconnected case.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from app.db.connection import get_engine
from app.main import app


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    app.dependency_overrides[get_engine] = lambda: engine
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_health_db_reports_connected_true_with_latency_and_database_name(client):
    response = client.get("/health/db")
    assert response.status_code == 200
    body = response.json()

    assert body["connected"] is True
    assert body["database"] == ":memory:"
    assert body["dialect"] == "sqlite"
    assert body["error"] is None
    assert isinstance(body["latency_ms"], (int, float))
    assert body["latency_ms"] >= 0


def test_health_db_never_leaks_credentials_in_the_response_body(client):
    body = client.get("/health/db").json()
    assert "password" not in str(body).lower()


def test_health_db_reports_disconnected_with_a_200_status():
    # A real, unreachable Postgres target - the failure is genuine, not
    # simulated - while keeping the HTTP status 200 per this endpoint's
    # own contract: the UI reads `connected`, not the status code.
    broken_engine = create_engine(
        "postgresql+psycopg2://user:pass@nonexistent-host.invalid:5432/neondb",
        connect_args={"connect_timeout": 1},
    )
    app.dependency_overrides[get_engine] = lambda: broken_engine
    try:
        response = TestClient(app).get("/health/db")
        assert response.status_code == 200
        body = response.json()
        assert body["connected"] is False
        assert body["database"] == "neondb"
        assert body["error"] == "Could not connect to the database."
    finally:
        app.dependency_overrides.clear()


def test_plain_health_endpoint_is_unaffected(client):
    # Guards against accidentally wiring the new DB-aware check into the
    # existing process-liveness endpoint.
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
