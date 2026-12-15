"""
Tests for Step 11's rate limiting wired into POST /query end to end
(app/api/routes_query.py's enforce_query_rate_limit dependency), through
the real app rather than calling app.core.rate_limiter directly - proving
the dependency is actually attached to the route, the 429 response shape
matches what app/api/errors.py promises elsewhere, and GET /health is
untouched.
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
def _clear_overrides():
    yield
    app.dependency_overrides.clear()


def _client_with_limit(seeded_engine, *, per_ip_per_minute=2, settings_overrides=None):
    fake_llm = FakeLLMClient(response="SELECT * FROM assets")
    app.dependency_overrides[get_engine] = lambda: seeded_engine
    app.dependency_overrides[get_llm_client] = lambda: fake_llm
    # Built ONCE and captured by the lambda below, not constructed inside
    # it: FastAPI calls a dependency_overrides entry fresh on every single
    # request (there's no caching unless the override itself provides it,
    # same as the real get_query_rate_limiter's @lru_cache does in
    # production) - a lambda that built a new QueryRateLimiter() per call
    # would silently never remember any previous request's count.
    limiter = QueryRateLimiter(
        per_ip_per_minute=per_ip_per_minute, per_ip_per_day=1000, global_per_day=1000
    )
    app.dependency_overrides[get_query_rate_limiter] = lambda: limiter
    if settings_overrides is not None:
        app.dependency_overrides[get_settings] = lambda: settings_overrides
    return TestClient(app, raise_server_exceptions=False)


def test_requests_within_the_limit_succeed(seeded_engine):
    client = _client_with_limit(seeded_engine, per_ip_per_minute=2)
    for _ in range(2):
        response = client.post("/query", json={"question": "show me all assets"})
        assert response.status_code == 200


def test_the_request_over_the_limit_gets_429_with_retry_after(seeded_engine):
    client = _client_with_limit(seeded_engine, per_ip_per_minute=2)
    for _ in range(2):
        assert client.post("/query", json={"question": "show me all assets"}).status_code == 200

    response = client.post("/query", json={"question": "one more, please"})

    assert response.status_code == 429
    assert "retry-after" in response.headers
    body = response.json()["detail"]
    assert body["code"] == "rate_limit_exceeded"
    assert body["reason"] == "per_ip_minute"
    assert body["retry_after_seconds"] >= 1


def test_a_blocked_query_never_reaches_the_llm(seeded_engine):
    """The rate-limit dependency must run (and short-circuit) before the
    route body - a blocked question shouldn't cost a Gemini call."""
    fake_llm = FakeLLMClient(response="SELECT * FROM assets")
    app.dependency_overrides[get_engine] = lambda: seeded_engine
    app.dependency_overrides[get_llm_client] = lambda: fake_llm
    limiter = QueryRateLimiter(per_ip_per_minute=1, per_ip_per_day=1000, global_per_day=1000)
    app.dependency_overrides[get_query_rate_limiter] = lambda: limiter
    client = TestClient(app, raise_server_exceptions=False)

    client.post("/query", json={"question": "first"})
    client.post("/query", json={"question": "second, should be blocked"})

    assert len(fake_llm.calls) == 1  # only the first request ever reached generate_sql()


def test_health_endpoint_is_never_rate_limited(seeded_engine):
    """GET /health (and, by the same reasoning, GET /health/db and
    GET /schema) have no rate-limit dependency attached at all - only
    POST /query does. Proven here by exhausting a tiny /query limit and
    then confirming /health still works."""
    client = _client_with_limit(seeded_engine, per_ip_per_minute=1)
    client.post("/query", json={"question": "spend the one allowed request"})
    client.post("/query", json={"question": "this one is blocked"})  # 429, doesn't matter here

    for _ in range(5):
        assert client.get("/health").status_code == 200


def test_trusts_x_forwarded_for_only_when_settings_say_so(seeded_engine):
    """Two different callers sharing the same TestClient (so the same raw
    TCP peer, "testclient") must be treated as separate IPs once
    rate_limit_trust_forwarded_for is on - and as the SAME IP when it's
    off, even though they send different X-Forwarded-For headers."""
    trusting_settings = Settings(rate_limit_trust_forwarded_for=True)
    client = _client_with_limit(
        seeded_engine, per_ip_per_minute=1, settings_overrides=trusting_settings
    )

    first = client.post(
        "/query",
        json={"question": "from visitor A"},
        headers={"X-Forwarded-For": "1.1.1.1"},
    )
    second = client.post(
        "/query",
        json={"question": "from visitor B"},
        headers={"X-Forwarded-For": "2.2.2.2"},
    )
    assert first.status_code == 200
    assert second.status_code == 200  # a different forwarded IP, so a fresh counter

    third = client.post(
        "/query",
        json={"question": "visitor A again"},
        headers={"X-Forwarded-For": "1.1.1.1"},
    )
    assert third.status_code == 429  # visitor A's own counter is already spent


def test_trusts_only_the_rightmost_forwarded_entry_not_the_leftmost(seeded_engine):
    """Render's own edge proxy is the only hop between the public internet
    and this app, and it APPENDS the real visitor's address to the right
    of whatever X-Forwarded-For it received - so the rightmost entry is
    the one hop we can actually trust. A caller is free to send any
    fabricated value(s) to the LEFT of that; prepending a different fake
    "client" IP on every request must NOT grant a fresh rate-limit counter
    each time, or the limiter would be trivial to bypass entirely."""
    trusting_settings = Settings(rate_limit_trust_forwarded_for=True)
    client = _client_with_limit(
        seeded_engine, per_ip_per_minute=1, settings_overrides=trusting_settings
    )

    # "9.9.9.9" is the one entry Render's own proxy would have appended -
    # it's identical on both requests. Everything to its left is a
    # caller-supplied, unverified prefix, and differs between the two.
    first = client.post(
        "/query",
        json={"question": "first"},
        headers={"X-Forwarded-For": "1.1.1.1, 9.9.9.9"},
    )
    assert first.status_code == 200

    second = client.post(
        "/query",
        json={"question": "second, spoofed leftmost entry"},
        headers={"X-Forwarded-For": "2.2.2.2, 9.9.9.9"},
    )
    assert second.status_code == 429  # same real (rightmost) IP, counter already spent


def test_ignores_x_forwarded_for_when_not_trusted(seeded_engine):
    untrusting_settings = Settings(rate_limit_trust_forwarded_for=False)
    client = _client_with_limit(
        seeded_engine, per_ip_per_minute=1, settings_overrides=untrusting_settings
    )

    first = client.post(
        "/query",
        json={"question": "claims to be visitor A"},
        headers={"X-Forwarded-For": "1.1.1.1"},
    )
    assert first.status_code == 200

    # A different claimed X-Forwarded-For does NOT grant a fresh counter -
    # both requests share the same real TestClient peer address, and that
    # peer address is what must be counted when the header isn't trusted.
    second = client.post(
        "/query",
        json={"question": "claims to be visitor B"},
        headers={"X-Forwarded-For": "2.2.2.2"},
    )
    assert second.status_code == 429
