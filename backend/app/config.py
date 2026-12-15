"""
Centralised settings, read from environment variables (see .env.example).

Nothing elsewhere in the app should read os.environ directly — go through
Settings so there is exactly one place that knows where config comes from.
This is also what makes swapping SQLite for Postgres a one-line change:
DATABASE_URL is the only thing that differs between environments.

Field names match the .env/.env.example variable names exactly (pydantic-
settings maps field_name -> FIELD_NAME by default), so what you set in
.env is actually read — nothing here silently falls back to a default
because of a name mismatch.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    # LLM
    gemini_api_key: str = ""
    # "gemini-2.5-flash" is a well-established, currently-available model as
    # of this writing. Model availability and free-tier limits change and
    # differ per account — check https://aistudio.google.com for what your
    # key can use, and override via GEMINI_MODEL in .env if needed.
    gemini_model: str = "gemini-2.5-flash"

    # Step 12: bounded retry with backoff around a Gemini call, for a
    # TRANSIENT provider failure only (503/504/408, a connection timeout,
    # or an unreachable host - see app.core.llm_client.LLMUnavailableError
    # and the retry loop in GeminiClient.generate()). This is unrelated to
    # app.core.correction_loop's self-correction retries, which handle a
    # SQL query that failed for a reason fixable by changing the SQL - a
    # provider outage can't be fixed by rewriting the query, so it isn't
    # routed through that loop at all. gemini_retry_max_attempts counts
    # the FIRST try, so 3 means up to 2 retries after an initial failure;
    # set it to 1 to disable retrying entirely.
    gemini_retry_max_attempts: int = 3
    gemini_retry_base_delay_seconds: float = 0.5
    gemini_retry_max_delay_seconds: float = 4.0

    # Database: sqlite:///./sql_agent.db locally, postgresql+psycopg2://... in prod (Neon)
    database_url: str = "sqlite:///./sql_agent.db"

    # Server
    port: int = 8000
    cors_origins: str = "http://localhost:5173"

    # App
    log_level: str = "INFO"

    # Agent behaviour
    max_rows: int = 100
    query_timeout_seconds: int = 10
    max_correction_attempts: int = 3
    # Step 3: cap on how many tables go into the prompt after schema
    # selection. Keep below the demo DB's 8 tables so selection actually
    # does something here; a real org's schema is where this earns its keep.
    schema_selection_max_tables: int = 6

    # Step 6: sample-value hints. For each low-cardinality text column
    # (severity, status, criticality, ...) in the tables about to be
    # prompted, show the model its real distinct values instead of letting
    # it guess one ('Critical' vs the actually-stored 'critical'). A
    # column with more than schema_sample_values_max_distinct distinct
    # values is treated as free text and left unsampled. See
    # app.core.schema_introspector.populate_sample_values for the
    # performance/security notes on what this queries and why it's safe
    # to turn off against a larger production schema.
    schema_sample_values_enabled: bool = True
    schema_sample_values_max_distinct: int = 12

    # Step 9 Phase 2 (performance tuning): against a networked database,
    # re-reading the full schema structure and re-sampling every column on
    # every single /query request was costing several real seconds per
    # request (SQLAlchemy's inspector issues several round trips per
    # table; populate_sample_values issues one more per sampled column).
    # Neither the structure nor a column's sample values depend on the
    # question being asked, so both are cached in-process for this many
    # seconds - see app/core/schema_cache.py. A migration or changed data
    # becomes visible again automatically once its TTL elapses, or sooner
    # via GET /schema?refresh=true.
    schema_structure_cache_ttl_seconds: float = 300.0
    schema_sample_value_cache_ttl_seconds: float = 300.0

    # Step 11: rate limiting on POST /query (see app/core/rate_limiter.py
    # for what each of these three numbers actually protects). This demo's
    # URL is public, so these are the only backstop on daily Gemini/Neon
    # free-tier spend - change these three to tune how strict the limiter
    # is, no code changes required.
    rate_limit_per_ip_per_minute: int = 10
    rate_limit_per_ip_per_day: int = 50
    rate_limit_global_per_day: int = 300

    # Render's edge is the only way a request reaches this app in
    # production - it proxies internally, so every request the process
    # sees already carries an X-Forwarded-For header naming the real
    # visitor, and nothing on the public internet can reach this process
    # directly to forge that header instead. Locally (and in any
    # deployment without that same guarantee), this must stay False so the
    # limiter uses the raw TCP peer address - trusting the header there
    # would let a caller claim to be any IP it likes and dodge the limiter
    # entirely. Set RATE_LIMIT_TRUST_FORWARDED_FOR=true only in the
    # deployed environment's own config (e.g. Render's dashboard), never
    # as the code default.
    rate_limit_trust_forwarded_for: bool = False

    def cors_origin_list(self) -> list[str]:
        """CORS_ORIGINS is a single comma-separated string in .env; split it here."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Cached singleton so Settings() is parsed from env only once per process."""
    return Settings()
