"""Bounded sliding-window rate limiters for login and write endpoints."""

import math
import os
import time
from collections import deque
from collections.abc import Callable
from threading import Lock


class FailedLoginLimiter:
    """Protect /auth/login against both per-(email, IP) brute force and per-IP spraying."""

    def __init__(
        self,
        max_failures: int = 5,
        per_ip_max_failures: int = 20,
        window_seconds: int = 15 * 60,
        max_entries: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_failures = max_failures
        self.per_ip_max_failures = per_ip_max_failures
        self.window_seconds = window_seconds
        self.max_entries = max_entries
        self.clock = clock
        self._failures: dict[tuple[str, str], deque[float]] = {}
        self._ip_failures: dict[str, deque[float]] = {}
        self._lock = Lock()

    def _prune(self, failures: deque[float], now: float) -> None:
        cutoff = now - self.window_seconds
        while failures and failures[0] <= cutoff:
            failures.popleft()

    def _evict_if_needed(self, store: dict, now: float) -> None:
        if len(store) < self.max_entries:
            return
        expired = [k for k, v in store.items() if not v or v[-1] <= now - self.window_seconds]
        for k in expired:
            store.pop(k, None)
        while len(store) >= self.max_entries:
            oldest_key = next(iter(store))
            store.pop(oldest_key, None)

    def _check_bucket(self, store: dict, key: object, limit: int, now: float) -> int | None:
        failures = store.get(key)
        if failures is None:
            return None
        self._prune(failures, now)
        if not failures:
            del store[key]
            return None
        if len(failures) < limit:
            return None
        return max(1, math.ceil(failures[0] + self.window_seconds - now))

    def retry_after(self, email: str, ip_address: str) -> int | None:
        """Seconds until another attempt is allowed, if either (email, ip) or ip is blocked."""
        with self._lock:
            now = self.clock()
            pair_wait = self._check_bucket(
                self._failures, (email, ip_address), self.max_failures, now
            )
            ip_wait = self._check_bucket(
                self._ip_failures, ip_address, self.per_ip_max_failures, now
            )
            if pair_wait is None and ip_wait is None:
                return None
            return max(pair_wait or 0, ip_wait or 0)

    def record_failure(self, email: str, ip_address: str) -> None:
        with self._lock:
            now = self.clock()
            pair_key = (email, ip_address)
            if pair_key not in self._failures:
                self._evict_if_needed(self._failures, now)
            failures = self._failures.setdefault(pair_key, deque())
            self._prune(failures, now)
            failures.append(now)

            if ip_address not in self._ip_failures:
                self._evict_if_needed(self._ip_failures, now)
            ip_bucket = self._ip_failures.setdefault(ip_address, deque())
            self._prune(ip_bucket, now)
            ip_bucket.append(now)

    def clear(self, email: str, ip_address: str) -> None:
        with self._lock:
            self._failures.pop((email, ip_address), None)

    def reset(self) -> None:
        """Clear state; used by isolated API tests."""
        with self._lock:
            self._failures.clear()
            self._ip_failures.clear()


class SlidingWindowRateLimiter:
    """Bounded per-key sliding-window rate limiter for authenticated write endpoints."""

    def __init__(
        self,
        max_requests: int,
        window_seconds: int = 60,
        max_entries: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_entries = max_entries
        self.clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = Lock()

    def consume(self, key: str) -> int | None:
        """Record a request if under limit; otherwise return Retry-After seconds."""
        if os.getenv("CIM_DISABLE_ACTION_RATE_LIMIT", "").lower() == "true":
            return None
        with self._lock:
            now = self.clock()
            cutoff = now - self.window_seconds
            bucket = self._hits.get(key)
            if bucket is not None:
                while bucket and bucket[0] <= cutoff:
                    bucket.popleft()
                if not bucket:
                    del self._hits[key]
                    bucket = None
            if bucket is not None and len(bucket) >= self.max_requests:
                return max(1, math.ceil(bucket[0] + self.window_seconds - now))
            if bucket is None:
                if len(self._hits) >= self.max_entries:
                    expired = [k for k, v in self._hits.items() if not v or v[-1] <= cutoff]
                    for k in expired:
                        self._hits.pop(k, None)
                    while len(self._hits) >= self.max_entries:
                        self._hits.pop(next(iter(self._hits)), None)
                bucket = deque()
                self._hits[key] = bucket
            bucket.append(now)
            return None

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


login_limiter = FailedLoginLimiter()
refresh_limiter = SlidingWindowRateLimiter(max_requests=60, window_seconds=60)
incident_create_limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=60)
attachment_upload_limiter = SlidingWindowRateLimiter(max_requests=60, window_seconds=60)
comment_write_limiter = SlidingWindowRateLimiter(max_requests=60, window_seconds=60)
