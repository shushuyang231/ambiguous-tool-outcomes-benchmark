"""Small transport decorator for provider-declared request-rate limits."""

from __future__ import annotations

import time
from typing import Any, Callable


class RateLimitedTransport:
    """Sleep between request starts; do not alter request bodies or responses."""

    def __init__(
        self,
        inner: Any,
        *,
        requests_per_minute: int,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if requests_per_minute <= 0:
            raise ValueError("requests_per_minute must be positive")
        self.inner = inner
        self.minimum_interval_seconds = 60.0 / float(requests_per_minute)
        self.sleep_fn = sleep_fn
        self._last_start: float | None = None
        self.sleep_events = 0
        self.total_sleep_seconds = 0.0

    def post_json(self, **kwargs: Any) -> Any:
        now = time.monotonic()
        if self._last_start is not None:
            delay = self.minimum_interval_seconds - (now - self._last_start)
            if delay > 0:
                self.sleep_events += 1
                self.total_sleep_seconds += delay
                self.sleep_fn(delay)
        self._last_start = time.monotonic()
        return self.inner.post_json(**kwargs)


__all__ = ["RateLimitedTransport"]
