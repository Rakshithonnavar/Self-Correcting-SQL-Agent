"""
Step 5 (audit log) follow-up: without this, nothing reliably reaches
Render's log viewer except by accident.

Before this module existed, no code anywhere called
logging.basicConfig() or attached a handler to the root logger. A
logging.Logger.info()/.warning() call from any "app.*" logger (including
app.api.errors, which already logs WARNING/ERROR on request failures, and
the new app.audit logger) would only ever surface via Python's "handler
of last resort" — which writes WARNING-and-above to stderr and does
nothing at all for INFO. That happened to be enough for
app.api.errors' WARNING/ERROR calls, but an INFO-level audit record would
have been silently dropped: never written anywhere, regardless of
LOG_LEVEL.

configure_logging() replaces that accident with an explicit, intentional
setup: one StreamHandler to stdout (what Render's log viewer reads),
timestamped and attributed to the logger name, at settings.log_level —
covering every "app.*" logger consistently, the audit log included, not
just whichever ones happen to log at WARNING or above.
"""

from __future__ import annotations

import logging

from app.config import Settings


def configure_logging(settings: Settings) -> None:
    """Idempotent: safe to call more than once (app.main is re-imported
    by every test that builds a fresh TestClient against it) without
    piling up duplicate handlers, which would otherwise print every log
    line that many times over."""
    root = logging.getLogger()
    if root.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(settings.log_level)
