"""Unit tests for the in-process auth rate limiter."""

import pytest
from fastapi import HTTPException


class _FakeClient:
    host = "203.0.113.9"


class _FakeRequest:
    client = _FakeClient()


def test_rate_limiter_blocks_after_limit(test_env):
    from app.core.rate_limit import check_rate_limit, reset_rate_limits

    reset_rate_limits()
    for _ in range(3):
        check_rate_limit(_FakeRequest(), "unit-test", limit=3)
    with pytest.raises(HTTPException) as exc:
        check_rate_limit(_FakeRequest(), "unit-test", limit=3)
    assert exc.value.status_code == 429
    assert exc.value.headers["Retry-After"]
