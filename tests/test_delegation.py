import hashlib
import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from agent_gateway.app import create_app
from agent_gateway.config import GatewayConfig
from agent_gateway.delegation import DelegationVerifier


def keypair():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    public = key.public_key().public_bytes(serialization.Encoding.PEM,
                                           serialization.PublicFormat.SubjectPublicKeyInfo)
    return private, public.decode()


PRIVATE, PUBLIC = keypair()
OTHER_PRIVATE, _ = keypair()


def config(require=False):
    return GatewayConfig.model_validate({
        "tools": {"payments.refund": {"risk": "medium", "requires_delegation": True,
                                      "required_scope": "reembolso:emitir"}},
        "agents": {"a": {
            "owner": "o", "risk": "medium", "autonomy": "L3", "monthly_budget_usd": 10,
            "token_sha256": hashlib.sha256(b"static").hexdigest(), "allowed_tools": ["payments.refund"],
            "delegation_actor": "reembolso", "require_delegated_token": require,
            "rules": [{"tool": "payments.refund", "when": {"arg": "amount", "gt": 25}, "then": "approval"}]}},
    })


@pytest.fixture
def client(tmp_path):
    app = create_app(config=config(), audit_path=str(tmp_path / "audit.jsonl"),
                     delegation=DelegationVerifier(issuer="w", public_key_pem=PUBLIC))
    return TestClient(app)


def token(key=PRIVATE, **changes):
    claims = {"iss": "w", "aud": "agent-gateway", "sub": "CLI-1", "exp": int(time.time()) + 60,
              "scope": "reembolso:emitir", "act": {"sub": "reembolso", "act": {"sub": "supervisor"}},
              "max_amount": "20", "order_id": "P1"}
    claims.update(changes)
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm="RS256")


def call(client, bearer, amount=10, order="P1", key=None, **body):
    arguments = {"order_id": order, "amount": amount, **({"operation_key": key} if key else {})}
    return client.post("/v1/tool-calls", json={"tool": "payments.refund", "arguments": arguments, **body},
                       headers={"Authorization": f"Bearer {bearer}", "X-Agent-Id": "a"})


def test_delegated_call_is_allowed(client):
    assert call(client, token()).status_code == 200


@pytest.mark.parametrize("changes", [
    {"aud": "mcp-orders"}, {"iss": "x"}, {"exp": 1}, {"act": None}, {"act": {"sub": "politica"}}, {"act": "x"}])
def test_bad_tokens(client, changes):
    assert call(client, token(**changes)).status_code == 401


def test_foreign_signature(client):
    assert call(client, token(OTHER_PRIVATE)).status_code == 401


@pytest.mark.parametrize("kwargs,changes,reason", [
    ({"amount": 21}, {}, "delegation_amount_cap"), ({"order": "P2"}, {}, "delegation_resource"),
    ({}, {"scope": "pedidos:leer"}, "delegation_scope"),
    ({"on_behalf_of": "CLI-2"}, {}, "delegation_subject_mismatch")])
def test_delegation_limits(client, kwargs, changes, reason):
    response = call(client, token(**changes), **kwargs)
    assert response.status_code == 403 and response.json()["reason"] == reason


def test_static_token_still_works_unless_forbidden(client, tmp_path):
    assert call(client, "static", on_behalf_of="CLI-1").status_code == 200
    strict = TestClient(create_app(config=config(require=True), audit_path=str(tmp_path / "b.jsonl")))
    assert call(strict, "static", on_behalf_of="CLI-1").status_code == 401


def test_same_key_is_replayed_not_repeated(client):
    first, second = call(client, token(), key="k"), call(client, token(), key="k")
    assert first.json() == second.json() and second.headers["idempotent-replay"] == "true"
    assert call(client, token(), amount=5, key="k").status_code == 409


def test_replayed_approval_keeps_its_id(client):
    bearer = token(max_amount="50")
    first, second = call(client, bearer, 30, key="k"), call(client, bearer, 30, key="k")
    assert first.status_code == 202 and first.json()["approval_id"] == second.json()["approval_id"]


def test_denied_call_frees_the_key(client):
    assert call(client, "static", key="k").status_code == 403  # no on_behalf_of
    assert call(client, "static", key="k", on_behalf_of="CLI-1").status_code == 200
