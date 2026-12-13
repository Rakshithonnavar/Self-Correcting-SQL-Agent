"""
Step 11: rate limiting for POST /query.

The deployed demo's URL is public and will be linked from a resume, so
anyone can send it questions - each one spends real, metered resources
this project runs on a free tier: a Gemini API call, and (on a self-
correction retry) several more. Three independent limits are enforced on
every /query request, each answering a different question:

  1. Per-IP, per-minute (RATE_LIMIT_PER_IP_PER_MINUTE): "how fast can one
     visitor send questions". Stops a single stuck retry loop, script, or
     deliberate burst from one caller - without punishing a person
     reading the result of one question before asking the next.
  2. Per-IP, per-day (RATE_LIMIT_PER_IP_PER_DAY): "how much can one
     visitor use in a day" - generous enough that a recruiter or
     interviewer exploring the demo never comes close to it, while still
     bounding any single IP's total daily cost.
  3. Global, per-day (RATE_LIMIT_GLOBAL_PER_DAY): the actual quota
     backstop. Gemini's free tier and this project's Neon free tier both
     have a fixed daily budget shared across every visitor; this is what
     keeps one unusually busy day - or one visitor spread across many
     IPs - from exhausting that budget for everyone else.

All three windows are counted against an ACCEPTED user question, once per
incoming HTTP request - never per Gemini call. A question that needed two
self-correction retries to answer still counts as ONE request against
these limits, not three: counting provider-side attempts here would make
a user-facing limit depend on an internal implementation detail the
caller never sees, and would make "how many questions can I ask" an
unanswerable question for a caller to reason about.

A request is checked against all three windows atomically: if every
window has room, all three are incremented together and the request is
allowed; if any window is already at its limit, nothing is incremented
(a blocked request costs the caller nothing against their own future
quota) and the caller is told which window to wait out, in seconds.

This is a fixed-window counter (not a sliding log or a token bucket) per
(IP, window): the simplest implementation that still gives the real
guarantee this needs ("no more than N per window"), at the cost of
allowing up to 2x the limit across a window *boundary* in the worst case
(e.g. N requests in the last second of one minute, then N more in the
first second of the next). That imprecision is an acceptable trade for a
single-process, free-tier, O(1)-per-request counter - a sliding log would
cost more memory and CPU per request for a guarantee this project doesn't
need.

Storage is a plain in-process dict behind a lock, the same pattern as
app.core.schema_cache - no Redis or external store, because this runs as
a single process on a free-tier host. Memory is bounded by opportunistic
pruning: once a window's dict grows past `max_tracked_ips` entries, the
next check() call drops every entry whose window has already expired
(O(n) over that one dict, only when the cap is actually exceeded) -
that's what keeps a long-running process from accumulating one stale
entry per distinct visitor IP forever.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

_MINUTE_SECONDS = 60.0
_DAY_SECONDS = 86_400.0


@dataclass(frozen=True)
class RateLimitResult:
    """What check() decided. `reason` and `retry_after_seconds` are only
    meaningful when `allowed` is False - a passing result carries neither,
    because there was nothing to report."""

    allowed: bool
    reason: str = ""
    retry_after_seconds: int = 0


@dataclass
class _Counter:
    window_start: float
    count: int


class QueryRateLimiter:
    """Enforces the three limits described in this module's docstring.
    Thread-safe: POST /query runs as a sync FastAPI route, which Starlette
    executes in a worker thread pool, so concurrent requests genuinely do
    call check() from different threads at once.

    `clock` defaults to time.monotonic and exists so tests can inject a
    fake, manually-advanced clock to prove window expiry deterministically
    (see tests/test_rate_limiter.py) without a real sleep() making the
    suite slow.
    """

    def __init__(
        self,
        *,
        per_ip_per_minute: int,
        per_ip_per_day: int,
        global_per_day: int,
        clock: Callable[[], float] = time.monotonic,
        max_tracked_ips: int = 10_000,
    ) -> None:
        if per_ip_per_minute < 1 or per_ip_per_day < 1 or global_per_day < 1:
            raise ValueError("rate limits must each be at least 1")
        self._per_ip_per_minute = per_ip_per_minute
        self._per_ip_per_day = per_ip_per_day
        self._global_per_day = global_per_day
        self._clock = clock
        self._max_tracked_ips = max_tracked_ips
        self._lock = threading.Lock()
        self._minute_counters: dict[str, _Counter] = {}
        self._day_counters: dict[str, _Counter] = {}
        self._global_counter: _Counter | None = None

    # --- introspection, for tests and future monitoring ---------------------

    @property
    def minute_bucket_count(self) -> int:
        """How many distinct IPs currently have a live (or not-yet-pruned)
        per-minute entry. Exposed for tests that prove pruning actually
        shrinks memory, and useful as a future /health-style metric."""
        return len(self._minute_counters)

    @property
    def day_bucket_count(self) -> int:
        """Same as minute_bucket_count, for the per-IP daily window - the
        one most worth bounding, since its entries live far longer."""
        return len(self._day_counters)

    # --- the actual check -----------------------------------------------------

    def check(self, client_ip: str) -> RateLimitResult:
        with self._lock:
            now = self._clock()

            blocked = self._blocked_result(
                self._minute_counters, client_ip, now, _MINUTE_SECONDS,
                self._per_ip_per_minute, "per_ip_minute",
            ) or self._blocked_result(
                self._day_counters, client_ip, now, _DAY_SECONDS,
                self._per_ip_per_day, "per_ip_day",
            ) or self._global_blocked_result(now)
            if blocked is not None:
                return blocked

            # Every window has room - commit all three increments together,
            # so a blocked request (above) never partially consumed quota.
            self._increment(self._minute_counters, client_ip, now, _MINUTE_SECONDS)
            self._increment(self._day_counters, client_ip, now, _DAY_SECONDS)
            self._increment_global(now)

            self._maybe_prune(self._minute_counters, now, _MINUTE_SECONDS)
            self._maybe_prune(self._day_counters, now, _DAY_SECONDS)

            return RateLimitResult(allowed=True)

    # --- per-IP window helpers ------------------------------------------------

    @staticmethod
    def _current_count(counters: dict[str, _Counter], key: str, now: float, window: float) -> int:
        counter = counters.get(key)
        if counter is None or now - counter.window_start >= window:
            return 0
        return counter.count

    @staticmethod
    def _retry_after(counters: dict[str, _Counter], key: str, now: float, window: float) -> int:
        counter = counters.get(key)
        if counter is None:
            return 1
        remaining = window - (now - counter.window_start)
        return max(1, math.ceil(remaining))

    def _blocked_result(
        self,
        counters: dict[str, _Counter],
        key: str,
        now: float,
        window: float,
        limit: int,
        reason: str,
    ) -> RateLimitResult | None:
        if self._current_count(counters, key, now, window) >= limit:
            return RateLimitResult(
                allowed=False,
                reason=reason,
                retry_after_seconds=self._retry_after(counters, key, now, window),
            )
        return None

    @staticmethod
    def _increment(counters: dict[str, _Counter], key: str, now: float, window: float) -> None:
        counter = counters.get(key)
        if counter is None or now - counter.window_start >= window:
            counters[key] = _Counter(window_start=now, count=1)
        else:
            counter.count += 1

    def _maybe_prune(self, counters: dict[str, _Counter], now: float, window: float) -> None:
        # Cheap check on every call (len() is O(1)); the O(n) sweep itself
        # only runs once the dict has actually grown past the cap, so a
        # process that never sees many distinct IPs never pays for this at
        # all. Only expired entries are dropped - a cap that's still being
        # pushed by genuinely-live entries is left alone (there's nothing
        # safe to evict yet; it will shrink back down as those expire too).
        if len(counters) <= self._max_tracked_ips:
            return
        expired = [key for key, counter in counters.items() if now - counter.window_start >= window]
        for key in expired:
            del counters[key]

    # --- global window (not keyed by IP) ---------------------------------------

    def _global_blocked_result(self, now: float) -> RateLimitResult | None:
        counter = self._global_counter
        if counter is None or now - counter.window_start >= _DAY_SECONDS:
            return None
        if counter.count >= self._global_per_day:
            remaining = _DAY_SECONDS - (now - counter.window_start)
            return RateLimitResult(
                allowed=False, reason="global_day", retry_after_seconds=max(1, math.ceil(remaining))
            )
        return None

    def _increment_global(self, now: float) -> None:
        counter = self._global_counter
        if counter is None or now - counter.window_start >= _DAY_SECONDS:
            self._global_counter = _Counter(window_start=now, count=1)
        else:
            counter.count += 1
