from __future__ import annotations

import time
from pathlib import Path
from typing import Callable

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from agent_gateway.app import create_app
from agent_gateway.auth import OidcVerifier
from agent_gateway.config import load_config

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "policy.example.yaml"
ISSUER = "https://idp.example.test"
AUDIENCE = "agent-gateway"
LEGACY_ADMIN = {"Authorization": "Bearer legacy-admin-token"}


class Clock:
    """Controllable clock so expiry, rate limits and monthly budgets are testable."""

    def __init__(self, start: float = 1_800_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


def _pem_pair() -> tuple[bytes, bytes]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    public = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return private, public


@pytest.fixture(scope="session")
def keys() -> tuple[bytes, bytes]:
    return _pem_pair()


@pytest.fixture(scope="session")
def other_keys() -> tuple[bytes, bytes]:
    return _pem_pair()


def mint(private_pem: bytes, sub: str, roles, *, aud=AUDIENCE, iss=ISSUER, exp_in=3600, alg="RS256", kid=None):
    now = int(time.time())
    claims = {"sub": sub, "roles": roles, "aud": aud, "iss": iss, "iat": now, "exp": now + exp_in}
    headers = {"kid": kid} if kid else None
    return jwt.encode(claims, private_pem, algorithm=alg, headers=headers)


@pytest.fixture()
def clock() -> Clock:
    return Clock()


@pytest.fixture()
def audit_path(tmp_path: Path) -> Path:
    return tmp_path / "audit.jsonl"


@pytest.fixture()
def db_path(tmp_path: Path) -> str:
    return str(tmp_path / "gateway.db")


@pytest.fixture()
def build_app(keys, clock) -> Callable[..., TestClient]:
    """Factory so tests can create a second instance on the same state (restart)."""

    def _build(audit_path: Path, db_path: str, *, admin_token: str | None = "legacy-admin-token",
               verifier: bool = True) -> TestClient:
        v = OidcVerifier(issuer=ISSUER, audience=AUDIENCE, public_key_pem=keys[1].decode()) if verifier else None
        app = create_app(config=load_config(CONFIG_PATH), audit_path=str(audit_path), db_path=db_path,
                         admin_token=admin_token, verifier=v, clock=clock)
        return TestClient(app)

    return _build


@pytest.fixture()
def client(build_app, audit_path, db_path) -> TestClient:
    return build_app(audit_path, db_path)


@pytest.fixture()
def h(keys) -> Callable[..., dict]:
    """Headers for a verified human: h("ana@example.com", "approver")."""

    def _h(sub: str, *roles: str) -> dict:
        return {"Authorization": f"Bearer {mint(keys[0], sub, list(roles))}"}

    return _h


def support(token: str = "demo-token-support") -> dict:
    return {"Authorization": f"Bearer {token}", "X-Agent-Id": "support-agent"}


def billing(token: str = "demo-token-billing") -> dict:
    return {"Authorization": f"Bearer {token}", "X-Agent-Id": "billing-agent"}


def triage(token: str = "demo-token-triage") -> dict:
    return {"Authorization": f"Bearer {token}", "X-Agent-Id": "triage-agent"}


def call(client, headers, tool, arguments=None, **extra):
    return client.post("/v1/tool-calls", headers=headers,
                       json={"tool": tool, "arguments": arguments or {}, **extra})
