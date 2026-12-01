from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent_gateway.app import create_app
from agent_gateway.config import load_config

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "policy.example.yaml"
ADMIN = {"Authorization": "Bearer test-admin-token"}


class Clock:
    """Controllable clock so expiry and monthly budgets are testable."""

    def __init__(self, start: float = 1_800_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


@pytest.fixture()
def clock() -> Clock:
    return Clock()


@pytest.fixture()
def audit_path(tmp_path: Path) -> Path:
    return tmp_path / "audit.jsonl"


@pytest.fixture()
def client(audit_path: Path, clock: Clock) -> TestClient:
    app = create_app(
        config=load_config(CONFIG_PATH),
        audit_path=str(audit_path),
        admin_token="test-admin-token",
        clock=clock,
    )
    return TestClient(app)


def support(token: str = "demo-token-support") -> dict:
    return {"Authorization": f"Bearer {token}", "X-Agent-Id": "support-agent"}


def billing(token: str = "demo-token-billing") -> dict:
    return {"Authorization": f"Bearer {token}", "X-Agent-Id": "billing-agent"}
