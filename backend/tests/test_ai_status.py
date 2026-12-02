"""The header's AI badge reflects a real request to the AI service, not just the configured provider."""
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.extraction.providers import ProviderError  # noqa: E402


class Fake:
    def __init__(self, error=None):
        self.error, self.pings = error, 0

    def ping(self):
        self.pings += 1
        if self.error:
            raise self.error


@pytest.fixture
def api(tmp_path, monkeypatch):
    from app import api, db
    monkeypatch.setattr(api, "store", db.Store(tmp_path / "ap.db"))
    monkeypatch.setattr(api.SETTINGS, "llm_provider", "anthropic")
    monkeypatch.setattr(api, "ai", {"state": "unchecked", "reason": "", "at": 0.0})
    return api


def settle(api):
    from fastapi.testclient import TestClient
    c = TestClient(api.app)
    first = c.get("/api/health").json()["ai"]
    for _ in range(200):
        if api.ai["state"] in ("ok", "down"):
            break
        time.sleep(0.01)
    return first, c.get("/api/health").json()["ai"]


def test_live_once_a_request_succeeds(api, monkeypatch):
    fake = Fake()
    monkeypatch.setattr(api, "make_provider", lambda s: fake)
    first, then = settle(api)
    assert first["state"] in ("checking", "ok") and then == {"state": "ok", "reason": ""}
    assert fake.pings == 1                                   # not again on every page load


@pytest.mark.parametrize("kind,reason", [("auth", "API key missing or rejected"), ("billing", "AI credit used up")])
def test_unavailable_says_why(api, monkeypatch, kind, reason):
    monkeypatch.setattr(api, "make_provider", lambda s: Fake(ProviderError(kind, "raw provider text")))
    _, then = settle(api)
    assert then == {"state": "down", "reason": reason}       # plain words, not the provider's raw error


def test_failing_check_is_retried_after_a_minute(api, monkeypatch):
    fake = Fake(ProviderError("transient", "timeout"))
    monkeypatch.setattr(api, "make_provider", lambda s: fake)
    settle(api)
    fake.error = None
    api.ai["at"] -= api.AI_RETRY_S + 1
    _, then = settle(api)
    assert then["state"] == "ok" and fake.pings == 2
