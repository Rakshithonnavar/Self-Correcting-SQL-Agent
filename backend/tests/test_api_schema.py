"""
Tests for Step 9 (Phase 1)'s GET /schema endpoint (app/api/routes_schema.py).

Same isolated-in-memory-SQLite pattern as test_api_query.py — no real
Gemini call is involved here at all (this endpoint never touches the LLM
client), so these tests only override get_engine.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

from app.db.connection import get_engine
from app.main import app


@pytest.fixture
def seeded_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE assets (id INTEGER PRIMARY KEY, name TEXT NOT NULL, "
                "environment TEXT)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE vulnerabilities ("
                "id INTEGER PRIMARY KEY, "
                "asset_id INTEGER NOT NULL REFERENCES assets(id), "
                "severity TEXT NOT NULL)"
            )
        )
    return engine


@pytest.fixture
def client(seeded_engine):
    app.dependency_overrides[get_engine] = lambda: seeded_engine
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_schema_endpoint_returns_dialect_and_tables(client):
    response = client.get("/schema")
    assert response.status_code == 200
    body = response.json()
    assert body["dialect"] == "sqlite"
    table_names = {t["name"] for t in body["tables"]}
    assert table_names == {"assets", "vulnerabilities"}


def test_schema_endpoint_returns_columns_with_types_and_flags(client):
    body = client.get("/schema").json()
    assets = next(t for t in body["tables"] if t["name"] == "assets")
    columns_by_name = {c["name"]: c for c in assets["columns"]}

    assert columns_by_name["id"]["primary_key"] is True
    assert columns_by_name["name"]["nullable"] is False
    assert columns_by_name["environment"]["nullable"] is True
    assert "INTEGER" in columns_by_name["id"]["type"].upper()


def test_schema_endpoint_returns_foreign_keys(client):
    body = client.get("/schema").json()
    vulnerabilities = next(t for t in body["tables"] if t["name"] == "vulnerabilities")
    assert vulnerabilities["foreign_keys"] == [
        {"column": "asset_id", "references_table": "assets", "references_column": "id"}
    ]


def test_schema_endpoint_returns_primary_key_columns(client):
    body = client.get("/schema").json()
    assets = next(t for t in body["tables"] if t["name"] == "assets")
    assert assets["primary_key_columns"] == ["id"]


def test_schema_endpoint_never_populates_sample_values(client):
    # This endpoint is deliberately cheap (see the module docstring): it
    # must never run populate_sample_values()'s per-column queries.
    body = client.get("/schema").json()
    for table in body["tables"]:
        for column in table["columns"]:
            assert "sample_values" not in column


def test_schema_endpoint_orders_tables_alphabetically(client):
    body = client.get("/schema").json()
    names = [t["name"] for t in body["tables"]]
    assert names == sorted(names)


# --- Step 9 Phase 2 (performance tuning): schema-structure caching --------


def test_schema_endpoint_second_call_is_served_from_cache(client, seeded_engine):
    """Not directly observable from the response body (this endpoint,
    unlike /query, has no trace field) - but a cache hit must still
    return the exact same structure, proving the cached path didn't
    silently drop or corrupt anything."""
    first = client.get("/schema").json()
    second = client.get("/schema").json()
    assert first == second


def test_schema_endpoint_refresh_param_sees_a_table_added_after_the_first_call(
    client, seeded_engine
):
    first = client.get("/schema").json()
    assert "audit_log" not in {t["name"] for t in first["tables"]}

    with seeded_engine.begin() as conn:
        conn.execute(text("CREATE TABLE audit_log (id INTEGER PRIMARY KEY)"))

    # Without refresh, the cached (now stale) structure would still be
    # served - this proves refresh=true actually bypasses it.
    refreshed = client.get("/schema", params={"refresh": "true"}).json()
    assert "audit_log" in {t["name"] for t in refreshed["tables"]}


def test_schema_endpoint_on_an_empty_database():
    empty_engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    app.dependency_overrides[get_engine] = lambda: empty_engine
    try:
        response = TestClient(app).get("/schema")
        assert response.status_code == 200
        assert response.json()["tables"] == []
    finally:
        app.dependency_overrides.clear()
