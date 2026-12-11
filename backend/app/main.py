"""
FastAPI app entrypoint.

Run locally (from backend/):
    uvicorn app.main:app --reload --port 8000
(or let config.py's PORT setting decide, if you add a run script later)
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import routes_health, routes_query, routes_schema
from app.api.errors import register_exception_handlers
from app.config import get_settings
from app.logging_config import configure_logging

settings = get_settings()
configure_logging(settings)

app = FastAPI(title="Self-Correcting SQL Agent", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Central error handling: anything raised as an app.core.errors.AgentError (or
# subclass) becomes a typed JSON error response (app/api/errors.py); anything
# else becomes a generic 500 with no internal detail leaked to the client.
register_exception_handlers(app)

app.include_router(routes_query.router)
app.include_router(routes_schema.router)
app.include_router(routes_health.router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
