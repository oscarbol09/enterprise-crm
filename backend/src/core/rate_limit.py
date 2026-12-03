"""
Distributed Sliding-Window Rate Limiting via Redis (with graceful in-memory fallback).
"""

import ipaddress
import time
from collections import defaultdict, deque
from collections.abc import Callable
from typing import Literal

import structlog
from fastapi import Request, status
from redis.asyncio import Redis

from src.core.config import settings
from src.core.exceptions import AppHTTPException
from src.core.security import decode_access_token

logger = structlog.get_logger(__name__)

_redis_client: Redis | None = None
_memory_buckets: dict[str, deque[float]] = defaultdict(deque)


def get_redis_client() -> Redis | None:
    global _redis_client
    if _redis_client is None and settings.RATE_LIMIT_ENABLED and settings.REDIS_URL:
        _redis_client = Redis.from_url(settings.REDIS_URL, decode_responses=True)
    return _redis_client


def set_redis_client(client: Redis | None) -> None:
    """Allows injecting fakeredis or a custom Redis client during testing."""
    global _redis_client
    _redis_client = client


def reset_memory_rate_limits() -> None:
    _memory_buckets.clear()


async def _check_redis_window(client: Redis, key: str, limit: int, window_seconds: int) -> bool:
    now_ms = int(time.time() * 1000)
    window_start_ms = now_ms - (window_seconds * 1000)
    member = f"{now_ms}:{time.perf_counter_ns()}"

    pipe = client.pipeline()
    pipe.zremrangebyscore(key, 0, window_start_ms)
    pipe.zadd(key, {member: now_ms})
    pipe.zcard(key)
    pipe.expire(key, window_seconds + 1)
    _, _, count, _ = await pipe.execute()
    return int(count) <= limit


def _check_memory_window(key: str, limit: int, window_seconds: int) -> bool:
    now = time.monotonic()
    cutoff = now - window_seconds
    bucket = _memory_buckets[key]
    while bucket and bucket[0] < cutoff:
        bucket.popleft()
    bucket.append(now)
    return len(bucket) <= limit


def _client_identity(request: Request, per: Literal["ip", "user"]) -> str:
    """
    Resolves the bucket owner. Behind a reverse proxy the client IP is only correct when uvicorn
    trusts the proxy (FORWARDED_ALLOW_IPS); otherwise every caller shares the proxy address.
    Authenticated endpoints therefore key by user id, falling back to IP for bad tokens.
    """
    if per == "user":
        auth_header = request.headers.get("authorization", "")
        scheme, _, token = auth_header.partition(" ")
        if scheme.lower() == "bearer" and token:
            try:
                return f"user:{decode_access_token(token)['sub']}"
            except (ValueError, KeyError):
                pass  # invalid tokens are rejected later by the auth dependency; limit them by IP
    peer_host = request.client.host if request.client else "unknown"
    try:
        peer_ip = ipaddress.ip_address(peer_host)
        is_trusted_proxy = peer_ip.is_private or peer_ip.is_loopback
    except ValueError:
        is_trusted_proxy = False

    if is_trusted_proxy:
        forwarded_for = request.headers.get("x-forwarded-for", "")
        candidate = forwarded_for.split(",")[0].strip() if forwarded_for else ""
        if not candidate:
            candidate = request.headers.get("x-real-ip", "").strip()
        if candidate:
            try:
                ipaddress.ip_address(candidate)
                return f"ip:{candidate}"
            except ValueError:
                pass
    return f"ip:{peer_host}"


async def enforce_rate_limit(scope: str, identity: str, limit: int, window_seconds: int = 60) -> None:
    """Counts one hit for `identity` in `scope` and raises 429 once the sliding window is full."""
    if not settings.RATE_LIMIT_ENABLED:
        return

    key = f"rl:{scope}:{identity}"
    client = get_redis_client()

    if client is not None:
        try:
            allowed = await _check_redis_window(client, key, limit, window_seconds)
        except Exception as exc:
            logger.warning("Redis rate limiter unavailable, falling back to local memory", error=str(exc))
            allowed = _check_memory_window(key, limit, window_seconds)
    else:
        allowed = _check_memory_window(key, limit, window_seconds)

    if not allowed:
        raise AppHTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded for {scope}. Retry after {window_seconds} seconds.",
            error_code="RATE_LIMIT_EXCEEDED",
            headers={"Retry-After": str(window_seconds)},
        )


def rate_limit(
    scope: str,
    limit: int,
    window_seconds: int = 60,
    *,
    per: Literal["ip", "user"] = "ip",
) -> Callable:
    """FastAPI dependency factory enforcing sliding-window limits per client IP or per user."""

    async def dependency(request: Request) -> None:
        await enforce_rate_limit(scope, _client_identity(request, per), limit, window_seconds)

    return dependency
