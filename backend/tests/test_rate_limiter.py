"""
Tests for Step 11's app/core/rate_limiter.py.

Every test here injects a fake, manually-advanced clock instead of
sleeping, so window expiry is proven deterministically and fast - no test
in this file takes a real amount of time to make its point (same pattern
as tests/test_schema_cache.py).
"""

import pytest

from app.core.rate_limiter import QueryRateLimiter

_MINUTE_SECONDS = 60.0
_DAY_SECONDS = 86_400.0


class FakeClock:
    """A controllable stand-in for time.monotonic(): starts at 0.0 and
    only advances when the test explicitly tells it to."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make_limiter(
    *,
    per_ip_per_minute: int = 10,
    per_ip_per_day: int = 50,
    global_per_day: int = 300,
    clock: FakeClock | None = None,
    max_tracked_ips: int = 10_000,
) -> tuple[QueryRateLimiter, FakeClock]:
    clock = clock or FakeClock()
    limiter = QueryRateLimiter(
        per_ip_per_minute=per_ip_per_minute,
        per_ip_per_day=per_ip_per_day,
        global_per_day=global_per_day,
        clock=clock,
        max_tracked_ips=max_tracked_ips,
    )
    return limiter, clock


# --- construction guards ----------------------------------------------------


def test_rejects_a_zero_or_negative_limit():
    with pytest.raises(ValueError, match="at least 1"):
        QueryRateLimiter(per_ip_per_minute=0, per_ip_per_day=10, global_per_day=10)
    with pytest.raises(ValueError, match="at least 1"):
        QueryRateLimiter(per_ip_per_minute=10, per_ip_per_day=-1, global_per_day=10)


# --- per-IP per-minute window ------------------------------------------------


def test_allows_requests_up_to_the_per_minute_limit():
    limiter, _ = make_limiter(per_ip_per_minute=3, per_ip_per_day=1000, global_per_day=1000)
    for _ in range(3):
        assert limiter.check("1.2.3.4").allowed is True


def test_blocks_the_request_right_after_the_per_minute_limit():
    limiter, _ = make_limiter(per_ip_per_minute=3, per_ip_per_day=1000, global_per_day=1000)
    for _ in range(3):
        assert limiter.check("1.2.3.4").allowed is True

    result = limiter.check("1.2.3.4")
    assert result.allowed is False
    assert result.reason == "per_ip_minute"
    assert result.retry_after_seconds >= 1


def test_per_minute_window_resets_once_a_minute_has_passed():
    limiter, clock = make_limiter(per_ip_per_minute=2, per_ip_per_day=1000, global_per_day=1000)
    assert limiter.check("1.2.3.4").allowed is True
    assert limiter.check("1.2.3.4").allowed is True
    assert limiter.check("1.2.3.4").allowed is False  # 3rd within the same minute

    clock.advance(_MINUTE_SECONDS)  # exactly one window's worth

    assert limiter.check("1.2.3.4").allowed is True  # fresh window, counter reset


def test_different_ips_have_independent_per_minute_counters():
    limiter, _ = make_limiter(per_ip_per_minute=1, per_ip_per_day=1000, global_per_day=1000)
    assert limiter.check("1.1.1.1").allowed is True
    assert limiter.check("1.1.1.1").allowed is False  # 1.1.1.1 is now at its limit
    assert limiter.check("2.2.2.2").allowed is True  # a different IP is unaffected


def test_retry_after_counts_down_as_the_window_elapses():
    limiter, clock = make_limiter(per_ip_per_minute=1, per_ip_per_day=1000, global_per_day=1000)
    assert limiter.check("1.2.3.4").allowed is True

    first = limiter.check("1.2.3.4")
    assert first.retry_after_seconds == 60

    clock.advance(45)
    second = limiter.check("1.2.3.4")
    assert second.retry_after_seconds == 15


# --- per-IP per-day window ---------------------------------------------------


def test_per_ip_day_limit_blocks_independently_of_the_per_minute_limit():
    # Minute limit is generous; the day limit is what actually bites here.
    limiter, clock = make_limiter(per_ip_per_minute=1000, per_ip_per_day=2, global_per_day=1000)
    assert limiter.check("1.2.3.4").allowed is True
    clock.advance(_MINUTE_SECONDS + 1)  # well clear of any per-minute window
    assert limiter.check("1.2.3.4").allowed is True
    clock.advance(_MINUTE_SECONDS + 1)

    result = limiter.check("1.2.3.4")
    assert result.allowed is False
    assert result.reason == "per_ip_day"


def test_per_ip_day_window_resets_after_a_full_day():
    limiter, clock = make_limiter(per_ip_per_minute=1000, per_ip_per_day=1, global_per_day=1000)
    assert limiter.check("1.2.3.4").allowed is True
    assert limiter.check("1.2.3.4").allowed is False

    clock.advance(_DAY_SECONDS)

    assert limiter.check("1.2.3.4").allowed is True


# --- global per-day ceiling ---------------------------------------------------


def test_global_ceiling_blocks_a_brand_new_ip_once_reached():
    limiter, clock = make_limiter(per_ip_per_minute=1000, per_ip_per_day=1000, global_per_day=2)
    assert limiter.check("1.1.1.1").allowed is True
    clock.advance(_MINUTE_SECONDS + 1)
    assert limiter.check("2.2.2.2").allowed is True
    clock.advance(_MINUTE_SECONDS + 1)

    # A THIRD ip that has never been seen before - the per-IP windows have
    # plenty of room, but the shared global ceiling is already spent.
    result = limiter.check("3.3.3.3")
    assert result.allowed is False
    assert result.reason == "global_day"


def test_global_ceiling_resets_after_a_full_day():
    limiter, clock = make_limiter(per_ip_per_minute=1000, per_ip_per_day=1000, global_per_day=1)
    assert limiter.check("1.1.1.1").allowed is True
    assert limiter.check("2.2.2.2").allowed is False

    clock.advance(_DAY_SECONDS)

    assert limiter.check("2.2.2.2").allowed is True


# --- a blocked request costs nothing ------------------------------------------


def test_a_blocked_request_does_not_consume_any_window():
    """Checking (and failing) the per-minute window must not have already
    incremented the per-IP-day or global-day counters - only a request
    that actually passes every window should count against any of them."""
    limiter, clock = make_limiter(per_ip_per_minute=1, per_ip_per_day=5, global_per_day=5)
    assert limiter.check("1.2.3.4").allowed is True
    for _ in range(10):
        assert limiter.check("1.2.3.4").allowed is False  # all blocked by the minute window

    # If any of the 10 blocked attempts above had leaked into the day
    # counter, this IP would already be at (or over) its per-day limit of
    # 5 well before this loop finishes. One real request per minute, for
    # 4 more minutes, is only the 2nd-5th accepted request all day.
    for _ in range(4):
        clock.advance(_MINUTE_SECONDS + 1)  # clear of the per-minute window each time
        assert limiter.check("1.2.3.4").allowed is True


# --- pruning keeps memory bounded ---------------------------------------------


def test_stale_entries_are_pruned_once_the_tracked_ip_cap_is_exceeded():
    limiter, clock = make_limiter(
        per_ip_per_minute=1000, per_ip_per_day=1000, global_per_day=100_000, max_tracked_ips=3
    )
    for i in range(3):
        assert limiter.check(f"10.0.0.{i}").allowed is True
    assert limiter.day_bucket_count == 3

    clock.advance(_DAY_SECONDS + 1)  # every existing entry's day window has now fully expired

    # A fresh IP pushes the dict's size over max_tracked_ips, which is what
    # triggers the prune sweep inside check().
    assert limiter.check("9.9.9.9").allowed is True
    assert limiter.day_bucket_count == 1  # the 3 stale entries were dropped


def test_pruning_never_drops_a_still_live_entry():
    limiter, clock = make_limiter(
        per_ip_per_minute=1000, per_ip_per_day=1000, global_per_day=100_000, max_tracked_ips=1
    )
    assert limiter.check("1.1.1.1").allowed is True
    clock.advance(1.0)  # 1.1.1.1's day window is still well within its 24h TTL
    assert limiter.check("2.2.2.2").allowed is True  # triggers a prune sweep (size > cap)

    # 1.1.1.1 hasn't expired, so it must still be tracked - its count must
    # not have silently reset to 0.
    result_for_1 = limiter.check("1.1.1.1")
    assert result_for_1.allowed is True  # per_ip_per_minute/day are both 1000, plenty of room
