"""
Tests for Step 2's POST /query endpoint (app/api/routes_query.py).

Overrides both FastAPI dependencies (get_engine, get_llm_client) so this
test suite never touches a real Gemini API and never touches dev.db —
it runs against an isolated in-memory SQLite engine seeded per test.

poolclass=StaticPool matters here: FastAPI's TestClient runs the request
(including dependency resolution) in a worker thread, not the thread that
seeded the fixture. A plain sqlite:///:memory: engine hands out a FRESH,
empty in-memory database to each new connection/thread, so the seeded row
silently disappears. StaticPool forces every checkout to reuse the same
single connection, so the seeded data is actually visible to the request.

Step 11 also adds an autouse fixture overriding get_query_rate_limiter
with a limiter whose limits are high enough that this whole file's many
/query calls (TestClient's fixed "testclient" peer address means every
call in this process looks like the same IP) can never collide with each
other. Rate limiting's own enforcement is proven separately, in
tests/test_api_rate_limit.py, with a dedicated low-limit override - this
file is about the query endpoint's own behavior, not the limiter.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

from app.config import Settings, get_settings
from app.core.llm_client import FakeLLMClient
from app.core.rate_limiter import QueryRateLimiter
from app.db.connection import get_engine
from app.dependencies import get_llm_client, get_query_rate_limiter
from app.main import app


@pytest.fixture
def seeded_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE assets (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"))
        conn.execute(text("INSERT INTO assets (id, name) VALUES (1, 'payments-api')"))
    return engine


@pytest.fixture(autouse=True)
def _disable_rate_limiting():
    """This file is about the query endpoint's own behavior, not the
    limiter - every test here (whether or not it uses the `client` fixture
    below) shares the same real get_query_rate_limiter lru_cache singleton
    unless overridden, and this file alone makes far more than
    settings.rate_limit_per_ip_per_minute's default of /query calls in a
    single test run. A limiter with no real ceiling removes that
    cross-test coupling; rate limiting's own enforcement is proven
    separately, with a deliberately low limit, in
    tests/test_api_rate_limit.py."""
    app.dependency_overrides[get_query_rate_limiter] = lambda: QueryRateLimiter(
        per_ip_per_minute=100_000, per_ip_per_day=100_000, global_per_day=100_000
    )
    yield
    app.dependency_overrides.pop(get_query_rate_limiter, None)


@pytest.fixture
def client(seeded_engine):
    fake_llm = FakeLLMClient(response="SELECT * FROM assets")
    app.dependency_overrides[get_engine] = lambda: seeded_engine
    app.dependency_overrides[get_llm_client] = lambda: fake_llm
    yield TestClient(app), fake_llm
    app.dependency_overrides.clear()


def test_health_endpoint():
    test_client = TestClient(app)
    response = test_client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_query_endpoint_returns_rows(client):
    test_client, _ = client
    response = test_client.post("/query", json={"question": "Show me all assets"})
    assert response.status_code == 200
    body = response.json()
    # Step 5's guardrail rewrites the SQL to cap its result size, so the
    # executed statement carries a LIMIT the model didn't write.
    assert body["sql"] == "SELECT * FROM assets LIMIT 101"
    assert body["row_count"] == 1
    assert body["rows"] == [{"id": 1, "name": "payments-api"}]
    assert body["error"] is None


def test_query_endpoint_sends_question_to_llm(client):
    test_client, fake_llm = client
    test_client.post("/query", json={"question": "Show me all assets"})
    assert len(fake_llm.calls) == 1
    assert "Show me all assets" in fake_llm.calls[0]


def test_query_endpoint_returns_error_on_bad_sql(client):
    test_client, fake_llm = client
    fake_llm._response = "SELECT * FROM table_that_does_not_exist"
    response = test_client.post("/query", json={"question": "anything"})
    assert response.status_code == 200  # Step 2: no retry yet, so this surfaces as a field
    body = response.json()
    assert body["error"] is not None
    assert body["rows"] == []


def test_query_endpoint_self_corrects_a_bad_table_name(client):
    test_client, fake_llm = client
    responses = iter(["SELECT * FROM asets", "SELECT * FROM assets"])
    fake_llm._responder = lambda _prompt: next(responses)
    fake_llm._response = None

    response = test_client.post("/query", json={"question": "show me all assets"})
    assert response.status_code == 200
    body = response.json()
    assert body["error"] is None
    assert body["row_count"] == 1
    assert body["sql"] == "SELECT * FROM assets LIMIT 101"
    assert body["attempts"] == 2


def test_query_endpoint_reports_attempts_as_one_on_first_try_success(client):
    test_client, _ = client
    response = test_client.post("/query", json={"question": "show me all assets"})
    assert response.json()["attempts"] == 1


def test_query_endpoint_blocks_an_unsafe_generated_statement(client, seeded_engine):
    test_client, fake_llm = client
    fake_llm._response = "DELETE FROM assets"

    response = test_client.post("/query", json={"question": "anything"})
    assert response.status_code == 200  # exhausted corrections -> reported in body, not raised
    body = response.json()
    assert body["error"] is not None
    assert "read-only SELECT" in body["error"]

    # Confirms the unsafe statement never reached the database, by
    # checking the row directly rather than through the same fake LLM
    # (which would just produce the same blocked statement again).
    with seeded_engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM assets")).scalar() == 1


def test_query_endpoint_reports_truncated_rows(client, seeded_engine):
    test_client, fake_llm = client
    with seeded_engine.begin() as conn:
        for i in range(2, 6):
            conn.execute(
                text("INSERT INTO assets (id, name) VALUES (:id, :name)"),
                {"id": i, "name": f"asset-{i}"},
            )
    fake_llm._response = "SELECT * FROM assets"

    app.dependency_overrides[get_settings] = lambda: Settings(max_rows=3)
    response = test_client.post("/query", json={"question": "show all assets"})

    assert response.status_code == 200
    body = response.json()
    assert body["truncated"] is True
    assert body["row_count"] == 3
    assert len(body["rows"]) == 3


# --- Step 6: sample-value hints wired into the request -------------------


def test_query_endpoint_includes_sample_value_hints_in_the_prompt():
    """Step 6: a low-cardinality text column's real values must reach the
    model's prompt, so it stops guessing a plausible-looking value like
    'Critical' when the data actually stores 'critical'."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE assets (id INTEGER PRIMARY KEY, name TEXT NOT NULL, "
                "criticality TEXT)"
            )
        )
        for i, crit in enumerate(["low", "medium", "high", "critical"], start=1):
            conn.execute(
                text("INSERT INTO assets (id, name, criticality) VALUES (:id, :name, :crit)"),
                {"id": i, "name": f"asset-{i}", "crit": crit},
            )

    fake_llm = FakeLLMClient(response="SELECT * FROM assets")
    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[get_llm_client] = lambda: fake_llm
    try:
        test_client = TestClient(app)
        test_client.post("/query", json={"question": "show me all assets"})
    finally:
        app.dependency_overrides.clear()

    assert len(fake_llm.calls) == 1
    assert "[values:" in fake_llm.calls[0]
    assert "critical" in fake_llm.calls[0]


def test_query_endpoint_can_disable_sample_value_hints_via_settings():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE assets (id INTEGER PRIMARY KEY, name TEXT NOT NULL, "
                "criticality TEXT)"
            )
        )
        conn.execute(text("INSERT INTO assets (id, name, criticality) VALUES (1, 'a', 'critical')"))

    fake_llm = FakeLLMClient(response="SELECT * FROM assets")
    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[get_llm_client] = lambda: fake_llm
    app.dependency_overrides[get_settings] = lambda: Settings(schema_sample_values_enabled=False)
    try:
        test_client = TestClient(app)
        test_client.post("/query", json={"question": "show me all assets"})
    finally:
        app.dependency_overrides.clear()

    assert "[values:" not in fake_llm.calls[0]


def test_query_endpoint_runs_a_literal_absent_from_sampled_values_as_is():
    """Step 7's eval harness showed Step 6 (Phase 2)'s old known-value
    guardrail was too aggressive: a value genuinely absent from the data
    was rejected as unsafe and retried to exhaustion instead of just
    running and coming back empty. The endpoint no longer blocks or
    retries this - it's a single successful attempt with an honest,
    empty result - all through the real route, not the loop directly."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE assets (id INTEGER PRIMARY KEY, name TEXT NOT NULL, "
                "criticality TEXT)"
            )
        )
        for i, crit in enumerate(["low", "medium", "high", "critical"], start=1):
            conn.execute(
                text("INSERT INTO assets (id, name, criticality) VALUES (:id, :name, :crit)"),
                {"id": i, "name": f"asset-{i}", "crit": crit},
            )

    fake_llm = FakeLLMClient(response="SELECT * FROM assets WHERE criticality = 'Critical'")
    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[get_llm_client] = lambda: fake_llm
    try:
        test_client = TestClient(app)
        response = test_client.post("/query", json={"question": "show critical assets"})
    finally:
        app.dependency_overrides.clear()

    body = response.json()
    assert response.status_code == 200
    assert body["error"] is None
    assert body["attempts"] == 1  # no retry - this was never rejected
    assert body["row_count"] == 0  # honestly empty, not corrected
    assert body["zero_rows"] is True


def test_query_endpoint_reports_zero_rows_on_a_genuinely_empty_result(client):
    test_client, fake_llm = client
    fake_llm._response = "SELECT * FROM assets WHERE id = 999999"

    response = test_client.post("/query", json={"question": "find a nonexistent asset"})

    assert response.status_code == 200
    body = response.json()
    assert body["error"] is None
    assert body["row_count"] == 0
    assert body["zero_rows"] is True


def test_query_endpoint_reports_zero_rows_as_false_when_rows_exist(client):
    test_client, _ = client
    response = test_client.post("/query", json={"question": "show me all assets"})
    assert response.json()["zero_rows"] is False


def test_query_endpoint_reports_all_null_for_an_aggregate_over_no_matching_rows(client):
    """SUM() over zero matching rows returns ONE row with a NULL value,
    not zero rows - zero_rows must be False here, and all_null must be
    True, confirming Step 6's result-validation check actually catches
    the case zero_rows can't."""
    test_client, fake_llm = client
    fake_llm._response = "SELECT SUM(id) AS total FROM assets WHERE id = 999999"

    response = test_client.post("/query", json={"question": "total id of nonexistent assets"})

    assert response.status_code == 200
    body = response.json()
    assert body["row_count"] == 1
    assert body["zero_rows"] is False
    assert body["all_null"] is True


def test_query_endpoint_reports_all_null_as_false_for_a_real_aggregate_result(client):
    test_client, fake_llm = client
    fake_llm._response = "SELECT SUM(id) AS total FROM assets"

    response = test_client.post("/query", json={"question": "total id of all assets"})

    assert response.json()["all_null"] is False


def test_query_endpoint_reports_all_null_as_false_on_a_genuinely_empty_result(client):
    test_client, fake_llm = client
    fake_llm._response = "SELECT * FROM assets WHERE id = 999999"

    response = test_client.post("/query", json={"question": "find a nonexistent asset"})

    body = response.json()
    assert body["zero_rows"] is True
    assert body["all_null"] is False  # a genuinely empty result is not the same as all-NULL rows


# --- Step 9 Phase 2: execution trace, built from real measurements -------


def test_query_endpoint_includes_a_trace_with_real_stages_and_a_success_attempt(client):
    test_client, _ = client
    response = test_client.post("/query", json={"question": "show me all assets"})
    body = response.json()

    trace = body["trace"]
    stage_names = [stage["name"] for stage in trace["stages"]]
    # sample_value_population is enabled by default (Settings default), so
    # all three pre-loop stages should be present and in pipeline order.
    assert stage_names == ["schema_introspection", "table_selection", "sample_value_population"]
    assert all(stage["duration_ms"] >= 0 for stage in trace["stages"])

    assert len(trace["attempts"]) == 1
    assert trace["attempts"][0]["stage"] == "success"
    assert trace["attempts"][0]["error"] is None
    assert trace["attempts"][0]["duration_ms"] >= 0

    assert trace["total_duration_ms"] >= 0
    # The total covers the whole handler, so it can never be smaller than
    # any single stage or attempt it contains.
    assert trace["total_duration_ms"] >= max(
        [s["duration_ms"] for s in trace["stages"]] + [a["duration_ms"] for a in trace["attempts"]]
    )


def test_query_endpoint_trace_omits_sample_value_population_when_disabled():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE assets (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"))
        conn.execute(text("INSERT INTO assets (id, name) VALUES (1, 'payments-api')"))

    fake_llm = FakeLLMClient(response="SELECT * FROM assets")
    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[get_llm_client] = lambda: fake_llm
    app.dependency_overrides[get_settings] = lambda: Settings(schema_sample_values_enabled=False)
    try:
        test_client = TestClient(app)
        response = test_client.post("/query", json={"question": "show me all assets"})
    finally:
        app.dependency_overrides.clear()

    stage_names = [stage["name"] for stage in response.json()["trace"]["stages"]]
    assert stage_names == ["schema_introspection", "table_selection"]


def test_query_endpoint_trace_records_every_correction_attempt(client):
    test_client, fake_llm = client
    responses = iter(["SELECT * FROM asets", "SELECT * FROM assets"])
    fake_llm._responder = lambda _prompt: next(responses)
    fake_llm._response = None

    response = test_client.post("/query", json={"question": "show me all assets"})
    trace = response.json()["trace"]

    assert len(trace["attempts"]) == 2
    assert trace["attempts"][0]["attempt_number"] == 1
    assert trace["attempts"][0]["stage"] == "validation"
    assert trace["attempts"][0]["error"] is not None
    assert trace["attempts"][1]["attempt_number"] == 2
    assert trace["attempts"][1]["stage"] == "success"
    assert trace["attempts"][1]["error"] is None


def test_query_endpoint_trace_is_present_even_when_every_attempt_fails(client):
    test_client, fake_llm = client
    fake_llm._response = "DELETE FROM assets"

    response = test_client.post("/query", json={"question": "anything"})
    trace = response.json()["trace"]

    assert len(trace["attempts"]) >= 1
    assert all(a["stage"] == "validation" for a in trace["attempts"])
    assert trace["total_duration_ms"] >= 0


# --- Step 9 Phase 2 (performance tuning): schema/sample-value caching ----


def test_query_endpoint_second_request_hits_the_schema_and_sample_caches(client):
    """The real point of the cache: an identical second request against
    the same engine must report cached=True for the two stages that talk
    to the database, while table_selection - never cached, already cheap
    - stays honestly False both times."""
    test_client, _ = client

    first = test_client.post("/query", json={"question": "show me all assets"}).json()
    stages_by_name = {s["name"]: s for s in first["trace"]["stages"]}
    assert stages_by_name["schema_introspection"]["cached"] is False
    assert stages_by_name["sample_value_population"]["cached"] is False
    assert stages_by_name["table_selection"]["cached"] is False

    second = test_client.post("/query", json={"question": "show me all assets"}).json()
    stages_by_name = {s["name"]: s for s in second["trace"]["stages"]}
    assert stages_by_name["schema_introspection"]["cached"] is True
    assert stages_by_name["sample_value_population"]["cached"] is True
    assert stages_by_name["table_selection"]["cached"] is False


def test_query_endpoint_cache_is_isolated_per_engine():
    """Two different engines (as two different tests, or two different
    deployments, would be) must never share a cached schema - the first
    engine's structure must not leak into a request against the second."""
    engine_a = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    with engine_a.begin() as conn:
        conn.execute(text("CREATE TABLE assets (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"))
        conn.execute(text("INSERT INTO assets (id, name) VALUES (1, 'a')"))

    engine_b = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    with engine_b.begin() as conn:
        conn.execute(text("CREATE TABLE assets (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"))
        conn.execute(text("INSERT INTO assets (id, name) VALUES (1, 'b')"))

    fake_llm = FakeLLMClient(response="SELECT * FROM assets")
    test_client = TestClient(app)

    app.dependency_overrides[get_engine] = lambda: engine_a
    app.dependency_overrides[get_llm_client] = lambda: fake_llm
    try:
        response_a = test_client.post("/query", json={"question": "show me all assets"})
    finally:
        app.dependency_overrides.clear()
    assert response_a.json()["trace"]["stages"][0]["cached"] is False

    app.dependency_overrides[get_engine] = lambda: engine_b
    app.dependency_overrides[get_llm_client] = lambda: fake_llm
    try:
        response_b = test_client.post("/query", json={"question": "show me all assets"})
    finally:
        app.dependency_overrides.clear()
    # A fresh engine must be a cache MISS, not a hit on engine_a's entry.
    assert response_b.json()["trace"]["stages"][0]["cached"] is False
    assert response_b.json()["rows"] == [{"id": 1, "name": "b"}]


def test_query_endpoint_requires_question_field(client):
    # Uses the overridden `client` fixture (not a bare TestClient) so this
    # test checks ONLY request validation, without also exercising the
    # real GeminiClient dependency (which would fail first on an empty key).
    test_client, _ = client
    response = test_client.post("/query", json={})
    assert response.status_code == 422


# --- Step 5 (audit log): one structured "app.audit" record per request ---


def test_a_successful_query_emits_exactly_one_audit_record(client, caplog):
    import json
    import logging

    caplog.set_level(logging.INFO, logger="app.audit")
    test_client, _ = client

    response = test_client.post("/query", json={"question": "Show me all assets"})
    assert response.status_code == 200

    audit_records = [r for r in caplog.records if r.name == "app.audit"]
    assert len(audit_records) == 1
    record = json.loads(audit_records[0].message)
    assert record["outcome"] == "success"
    assert record["question"] == "Show me all assets"
    assert record["row_count"] == 1
    assert record["blocked_by_guardrail"] is False
    assert record["error"] is None
    # The audit record's duration must agree with what the user actually
    # sees in the execution trace, not a second, independent measurement.
    trace_duration = response.json()["trace"]["total_duration_ms"]
    assert record["duration_ms"] == pytest.approx(trace_duration, abs=1)


def test_a_guardrail_blocked_query_emits_an_audit_record_flagged_as_such(client, caplog):
    import json
    import logging

    caplog.set_level(logging.INFO, logger="app.audit")
    test_client, fake_llm = client
    fake_llm._response = "DELETE FROM assets"

    response = test_client.post("/query", json={"question": "anything"})

    assert response.status_code == 200
    audit_records = [r for r in caplog.records if r.name == "app.audit"]
    assert len(audit_records) == 1
    record = json.loads(audit_records[0].message)
    assert record["outcome"] == "failed"
    assert record["blocked_by_guardrail"] is True
    assert record["row_count"] is None
    assert record["error"] is not None


def test_a_self_corrected_success_still_emits_exactly_one_audit_record(client, caplog):
    # Step 4's self-correction can take several attempts before
    # succeeding — the audit log must record the final outcome once, not
    # once per attempt (that per-attempt detail already lives in the
    # execution trace, not the audit log).
    import json
    import logging

    caplog.set_level(logging.INFO, logger="app.audit")
    test_client, fake_llm = client
    responses = iter(["SELECT * FROM asets", "SELECT * FROM assets"])
    fake_llm._responder = lambda _prompt: next(responses)
    fake_llm._response = None

    response = test_client.post("/query", json={"question": "show me all assets"})

    assert response.status_code == 200
    audit_records = [r for r in caplog.records if r.name == "app.audit"]
    assert len(audit_records) == 1
    record = json.loads(audit_records[0].message)
    assert record["outcome"] == "success"
    assert record["attempt_count"] == 2
