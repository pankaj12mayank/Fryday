"""Small in-process sliding-window rate limiter for auth endpoints.

Single-instance deployments are covered. For multi-replica deployments this
should move to Redis (see the future scope).
"""

from collections import defaultdict, deque
from threading import Lock
from time import monotonic

from fastapi import HTTPException, Request, status

from app.core.config import get_settings

_buckets: dict[str, deque[float]] = defaultdict(deque)
_lock = Lock()


def reset_rate_limits() -> None:
    """Clear all buckets (tests / process restart)."""
    with _lock:
        _buckets.clear()


def check_rate_limit(
    request: Request,
    scope: str,
    *,
    limit: int | None = None,
    window_seconds: int = 60,
) -> None:
    """Raise HTTP 429 when this client exceeded ``limit`` calls for ``scope``."""
    max_requests = int(limit or get_settings().AUTH_RATE_LIMIT_PER_MINUTE or 20)
    client = (request.client.host if request.client else "unknown") or "unknown"
    key = f"{scope}:{client}"
    now = monotonic()
    with _lock:
        bucket = _buckets[key]
        while bucket and now - bucket[0] > window_seconds:
            bucket.popleft()
        if len(bucket) >= max_requests:
            retry_after = max(1, int(window_seconds - (now - bucket[0])))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many attempts. Wait a minute and try again.",
                headers={"Retry-After": str(retry_after)},
            )
        bucket.append(now)
