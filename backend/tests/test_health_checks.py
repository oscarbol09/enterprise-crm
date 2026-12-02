"""Liveness and readiness probes used by Docker, Railway and load balancers."""

from httpx import AsyncClient
from src.core import database


async def test_liveness_never_depends_on_backing_services(client: AsyncClient) -> None:
    for path in ("/health", "/health/live"):
        resp = await client.get(path)
        assert resp.status_code == 200
        assert resp.json()["status"] == "healthy"


async def test_readiness_reports_ready_when_database_and_redis_answer(client: AsyncClient) -> None:
    resp = await client.get("/health/ready")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ready", "checks": {"database": "ok", "redis": "ok"}}


async def test_readiness_is_degraded_but_serving_when_redis_is_down(client: AsyncClient, fake_redis) -> None:
    async def broken_ping() -> bool:
        raise ConnectionError("redis down")

    fake_redis.ping = broken_ping
    resp = await client.get("/health/ready")
    assert resp.status_code == 200
    assert resp.json()["status"] == "degraded"
    assert resp.json()["checks"]["redis"] == "unavailable"


async def test_readiness_fails_when_database_is_unreachable(client: AsyncClient, monkeypatch) -> None:
    class UnreachableEngine:
        def connect(self):
            raise OSError("connection refused")

    monkeypatch.setattr(database, "engine", UnreachableEngine())
    resp = await client.get("/health/ready")
    assert resp.status_code == 503
    assert resp.json()["checks"]["database"] == "unavailable"
