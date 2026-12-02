"""The AI copilot ships disabled; its routes must not exist unless explicitly enabled."""

import importlib

import pytest
from fastapi import FastAPI


def _paths_with_flag(monkeypatch: pytest.MonkeyPatch, enabled: bool) -> set[str]:
    from src.api.v1 import router as router_module
    from src.core.config import settings

    monkeypatch.setattr(settings, "FEATURE_AI_COPILOT", enabled)
    reloaded = importlib.reload(router_module)
    app = FastAPI()
    app.include_router(reloaded.api_v1_router, prefix="/api/v1")
    return set(app.openapi()["paths"])


@pytest.fixture(autouse=True)
def restore_router_module():
    yield
    from src.api.v1 import router as router_module

    importlib.reload(router_module)


def test_ai_routes_are_absent_when_flag_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    paths = _paths_with_flag(monkeypatch, enabled=False)
    assert not any(p.startswith("/api/v1/ai/") for p in paths)
    assert not any(p.startswith("/api/v1/settings/llm-credentials") for p in paths)
    assert "/api/v1/mcp/execute" in paths


def test_ai_routes_are_mounted_when_flag_is_on(monkeypatch: pytest.MonkeyPatch) -> None:
    paths = _paths_with_flag(monkeypatch, enabled=True)
    assert "/api/v1/ai/copilot/summarize-interaction" in paths
    assert "/api/v1/settings/llm-credentials" in paths
