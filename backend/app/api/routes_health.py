"""
GET /health/db - a real, measured liveness check against the connected
database, distinct from GET /health in app/main.py (which only proves
the FastAPI process itself is running, not that it can reach a
database).

Returns the database name (from the engine's own URL, never the raw
connection string - see app.core.health's docstring for why that can
never carry a credential) and a round-trip latency in milliseconds,
both real and measured on this request. The frontend polls this to
drive the header's connection pill honestly, instead of inferring
liveness from whenever /schema last happened to succeed.

Always answers 200, whether or not the database is reachable: the
response body's `connected` field carries the real result. This is
deliberately not wired up as Render's platform-level health check (that
stays on the plain, dependency-free GET /health) - a single slow Neon
cold-start round trip flips this endpoint to connected=false, and we
don't want a hosting platform restarting the whole service over a
transient, self-correcting blip; this endpoint is for the UI to *show*
that honestly, not for infrastructure to act on.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.engine import Engine

from app.core.health import check_database_health
from app.db.connection import get_engine

router = APIRouter()


class DatabaseHealthResponse(BaseModel):
    connected: bool
    database: str | None
    dialect: str
    latency_ms: float
    error: str | None = None


@router.get("/health/db", response_model=DatabaseHealthResponse)
def get_database_health(engine: Engine = Depends(get_engine)) -> DatabaseHealthResponse:
    health = check_database_health(engine)
    return DatabaseHealthResponse(
        connected=health.connected,
        database=health.database,
        dialect=health.dialect,
        latency_ms=round(health.latency_ms, 1),
        error=health.error,
    )
