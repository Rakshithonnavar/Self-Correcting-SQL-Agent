"""
FastAPI dependency providers.

Kept separate from app/config.py and app/core/llm_client.py so routes can
depend on `get_llm_client` and tests can override it with a FakeLLMClient
via app.dependency_overrides, without touching real settings or the real
Gemini SDK.
"""

from functools import lru_cache

from app.config import get_settings
from app.core.llm_client import GeminiClient, LLMClient
from app.core.rate_limiter import QueryRateLimiter
from app.core.schema_cache import SampleValueCache, SchemaStructureCache


@lru_cache
def get_llm_client() -> LLMClient:
    settings = get_settings()
    return GeminiClient(
        api_key=settings.gemini_api_key,
        model_name=settings.gemini_model,
        retry_max_attempts=settings.gemini_retry_max_attempts,
        retry_base_delay_seconds=settings.gemini_retry_base_delay_seconds,
        retry_max_delay_seconds=settings.gemini_retry_max_delay_seconds,
    )


@lru_cache
def get_schema_structure_cache() -> SchemaStructureCache:
    """Process-wide singleton, same pattern as get_llm_client() above - one
    cache instance shared by every request (and by both /query and
    /schema, which both read schema structure), so a hit in one route is
    visible to the other. Tests override this via app.dependency_overrides
    when they need a controlled TTL/clock; left alone, it reads its TTL
    from the real Settings."""
    settings = get_settings()
    return SchemaStructureCache(ttl_seconds=settings.schema_structure_cache_ttl_seconds)


@lru_cache
def get_sample_value_cache() -> SampleValueCache:
    """Process-wide singleton; see get_schema_structure_cache() above."""
    settings = get_settings()
    return SampleValueCache(ttl_seconds=settings.schema_sample_value_cache_ttl_seconds)


@lru_cache
def get_query_rate_limiter() -> QueryRateLimiter:
    """Process-wide singleton, same reasoning as get_llm_client() above:
    every /query request must share one counter per IP, not get a fresh
    one per request. Tests override this via app.dependency_overrides when
    they need a controlled limit or clock; left alone, it reads its limits
    from the real Settings."""
    settings = get_settings()
    return QueryRateLimiter(
        per_ip_per_minute=settings.rate_limit_per_ip_per_minute,
        per_ip_per_day=settings.rate_limit_per_ip_per_day,
        global_per_day=settings.rate_limit_global_per_day,
    )
