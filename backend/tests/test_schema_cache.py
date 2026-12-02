"""
Tests for Step 9 Phase 2's performance fix (app/core/schema_cache.py).

Every test here injects a fake, manually-advanced clock instead of
sleeping, so TTL expiry is proven deterministically and fast - no test in
this file takes a real amount of time to make its point.
"""

from sqlalchemy import create_engine

from app.core.schema_cache import SampleValueCache, SchemaStructureCache


class FakeClock:
    """A controllable stand-in for time.monotonic(): starts at 0.0 and
    only advances when the test explicitly tells it to."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make_engine():
    return create_engine("sqlite:///:memory:")


# --- SchemaStructureCache ----------------------------------------------------


def test_schema_structure_cache_misses_when_nothing_cached_yet():
    cache = SchemaStructureCache(ttl_seconds=60)
    engine = make_engine()
    assert cache.get(engine) is None


def test_schema_structure_cache_returns_what_was_set():
    cache = SchemaStructureCache(ttl_seconds=60)
    engine = make_engine()
    sentinel = object()
    cache.set(engine, sentinel)  # type: ignore[arg-type]
    assert cache.get(engine) is sentinel


def test_schema_structure_cache_entry_expires_after_its_ttl():
    clock = FakeClock()
    cache = SchemaStructureCache(ttl_seconds=10, clock=clock)
    engine = make_engine()
    cache.set(engine, object())  # type: ignore[arg-type]

    clock.advance(9.999)
    assert cache.get(engine) is not None

    clock.advance(0.002)  # now past the 10-second TTL
    assert cache.get(engine) is None


def test_schema_structure_cache_keeps_different_engines_isolated():
    cache = SchemaStructureCache(ttl_seconds=60)
    engine_a, engine_b = make_engine(), make_engine()
    sentinel_a = object()
    cache.set(engine_a, sentinel_a)  # type: ignore[arg-type]

    assert cache.get(engine_a) is sentinel_a
    assert cache.get(engine_b) is None  # never set for this engine


def test_schema_structure_cache_invalidate_forces_a_miss_before_ttl():
    cache = SchemaStructureCache(ttl_seconds=600)
    engine = make_engine()
    cache.set(engine, object())  # type: ignore[arg-type]
    assert cache.get(engine) is not None

    cache.invalidate(engine)
    assert cache.get(engine) is None


def test_schema_structure_cache_invalidate_on_an_unset_engine_is_a_noop():
    cache = SchemaStructureCache(ttl_seconds=60)
    cache.invalidate(make_engine())  # must not raise


# --- SampleValueCache ---------------------------------------------------------


def test_sample_value_cache_misses_when_nothing_cached_yet():
    cache = SampleValueCache(ttl_seconds=60)
    hit, values = cache.get(make_engine(), "assets", "criticality")
    assert hit is False
    assert values is None


def test_sample_value_cache_returns_what_was_set():
    cache = SampleValueCache(ttl_seconds=60)
    engine = make_engine()
    cache.set(engine, "assets", "criticality", ["critical", "high", "low", "medium"])
    hit, values = cache.get(engine, "assets", "criticality")
    assert hit is True
    assert values == ["critical", "high", "low", "medium"]


def test_sample_value_cache_can_cache_the_fact_that_a_column_has_no_sample_values():
    """None is a valid, cacheable value here - a free-text column's answer
    is "I checked, it has none", not "never checked"."""
    cache = SampleValueCache(ttl_seconds=60)
    engine = make_engine()
    cache.set(engine, "vulnerabilities", "title", None)
    hit, values = cache.get(engine, "vulnerabilities", "title")
    assert hit is True
    assert values is None


def test_sample_value_cache_entry_expires_after_its_ttl():
    clock = FakeClock()
    cache = SampleValueCache(ttl_seconds=5, clock=clock)
    engine = make_engine()
    cache.set(engine, "assets", "criticality", ["critical"])

    clock.advance(4.999)
    assert cache.get(engine, "assets", "criticality") == (True, ["critical"])

    clock.advance(0.002)
    assert cache.get(engine, "assets", "criticality") == (False, None)


def test_sample_value_cache_keys_are_independent_per_column():
    cache = SampleValueCache(ttl_seconds=60)
    engine = make_engine()
    cache.set(engine, "assets", "criticality", ["critical", "high"])
    # A different column on the same table, and the same column name on a
    # different table, must each be their own cache entry.
    assert cache.get(engine, "assets", "environment") == (False, None)
    assert cache.get(engine, "vulnerabilities", "criticality") == (False, None)


def test_sample_value_cache_keeps_different_engines_isolated():
    cache = SampleValueCache(ttl_seconds=60)
    engine_a, engine_b = make_engine(), make_engine()
    cache.set(engine_a, "assets", "criticality", ["critical"])
    assert cache.get(engine_b, "assets", "criticality") == (False, None)


def test_sample_value_cache_invalidate_all_only_clears_the_named_engine():
    cache = SampleValueCache(ttl_seconds=600)
    engine_a, engine_b = make_engine(), make_engine()
    cache.set(engine_a, "assets", "criticality", ["critical"])
    cache.set(engine_b, "assets", "criticality", ["critical"])

    cache.invalidate_all(engine_a)

    assert cache.get(engine_a, "assets", "criticality") == (False, None)
    assert cache.get(engine_b, "assets", "criticality") == (True, ["critical"])
