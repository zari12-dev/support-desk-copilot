"""Shared fixtures: every test gets an isolated temporary SQLite DB and an injectable provider."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Optional

import pytest
from fastapi.testclient import TestClient

from app.config import DATA_DIR, Settings
from app.main import create_app
from app.providers import MockProvider


class SpyProvider:
    """Wraps a behaviour so tests can count calls and swap outcomes mid-test."""

    name = "mock"
    model = "spy"

    def __init__(self, behaviour: Optional[Callable[..., str]] = None) -> None:
        self.calls = 0
        self.behaviour = behaviour or MockProvider().generate

    def generate(self, ticket_id: int, ticket: dict[str, str], policies: list[dict[str, Any]]) -> str:
        self.calls += 1
        return self.behaviour(ticket_id, ticket, policies)


@pytest.fixture
def provider() -> SpyProvider:
    return SpyProvider()


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "test_support.db"


@pytest.fixture
def client(db_path: Path, provider: SpyProvider):
    app = create_app(Settings(llm_mode="mock", db_path=db_path), provider=provider)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def eval_cases() -> list[dict[str, Any]]:
    return json.loads((DATA_DIR / "eval_cases.json").read_text(encoding="utf-8"))


@pytest.fixture
def make_ticket(client: TestClient):
    def _make(subject: str = "Return request",
              message: str = "Can I return an unopened item delivered 10 days ago?") -> dict[str, Any]:
        res = client.post("/api/tickets", json={"subject": subject, "message": message})
        assert res.status_code == 201, res.text
        return res.json()
    return _make


@pytest.fixture
def drafted(client: TestClient, make_ticket):
    def _drafted(**kwargs: str) -> dict[str, Any]:
        t = make_ticket(**kwargs)
        res = client.post(f"/api/tickets/{t['id']}/generate", json={"revision": t["revision"]})
        assert res.status_code == 200, res.text
        return res.json()
    return _drafted
