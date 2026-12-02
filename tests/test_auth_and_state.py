"""JWT verification hardening and durable state across restarts."""

import jwt
import pytest
from cryptography.hazmat.primitives import serialization

from agent_gateway.auth import AuthError, OidcVerifier
from conftest import AUDIENCE, ISSUER, billing, call, mint, support


def verifier(keys, **kw):
    return OidcVerifier(issuer=ISSUER, audience=AUDIENCE, public_key_pem=keys[1].decode(), **kw)


# --------------------------------------------------------------- JWT checks
def test_valid_token_yields_a_verified_principal(keys):
    p = verifier(keys).verify(mint(keys[0], "ana@example.com", ["approver"]))
    assert p.id == "ana@example.com" and p.verified and "approver" in p.roles


def test_a_single_string_role_claim_is_accepted(keys):
    p = verifier(keys).verify(mint(keys[0], "x", "auditor"))
    assert p.roles == {"auditor"}


@pytest.mark.parametrize("kwargs", [
    {"exp_in": -3600},                       # expired
    {"aud": "someone-else"},                 # wrong audience
    {"iss": "https://evil.example"},         # wrong issuer
])
def test_bad_claims_are_rejected(keys, kwargs):
    with pytest.raises(AuthError):
        verifier(keys).verify(mint(keys[0], "ana", ["approver"], **kwargs))


def test_token_signed_by_another_key_is_rejected(keys, other_keys):
    with pytest.raises(AuthError):
        verifier(keys).verify(mint(other_keys[0], "ana", ["approver"]))


def test_algorithm_confusion_and_unsigned_tokens_are_rejected(keys):
    # HS256 signed with the *public key* as the secret: the classic confusion attack.
    import base64, hashlib, hmac, json

    def b64(b):
        return base64.urlsafe_b64encode(b).rstrip(b"=").decode()

    header = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = b64(json.dumps({"sub": "ana", "roles": ["admin"], "aud": AUDIENCE, "iss": ISSUER,
                              "exp": 4_000_000_000}).encode())
    sig = b64(hmac.new(keys[1], f"{header}.{payload}".encode(), hashlib.sha256).digest())
    with pytest.raises(AuthError):
        verifier(keys).verify(f"{header}.{payload}.{sig}")

    unsigned = f"{b64(json.dumps({'alg': 'none'}).encode())}.{payload}."
    with pytest.raises(AuthError):
        verifier(keys).verify(unsigned)


def test_symmetric_algorithms_cannot_be_configured(keys):
    with pytest.raises(ValueError, match="asymmetric"):
        verifier(keys, algorithms=("HS256",))


def test_jwks_selects_the_key_by_kid(keys, other_keys):
    def jwk(pem, kid):
        pub = serialization.load_pem_public_key(pem)
        d = jwt.algorithms.RSAAlgorithm.to_jwk(pub, as_dict=True)
        d.update({"kid": kid, "use": "sig", "alg": "RS256"})
        return d

    jwks = {"keys": [jwk(other_keys[1], "old"), jwk(keys[1], "current")]}
    v = OidcVerifier(issuer=ISSUER, audience=AUDIENCE, jwks=jwks)
    assert v.verify(mint(keys[0], "ana", ["approver"], kid="current")).id == "ana"
    with pytest.raises(AuthError):
        v.verify(mint(keys[0], "ana", ["approver"], kid="unknown"))


def test_api_rejects_forged_or_expired_human_tokens(client, keys, other_keys):
    approval_id = call(client, support(), "tickets.close", {"ticket_id": "T-1"}).json()["approval_id"]
    for token in (mint(other_keys[0], "ana", ["approver"]), mint(keys[0], "ana", ["approver"], exp_in=-60)):
        r = client.post(f"/v1/approvals/{approval_id}/decision",
                        headers={"Authorization": f"Bearer {token}"}, json={"approve": True})
        assert r.status_code == 401


# ---------------------------------------------------- credential rotation
def test_agent_token_rotation_accepts_old_and_new_digests(tmp_path):
    import hashlib

    from agent_gateway.config import GatewayConfig

    old, new = "old-token", "new-token"
    cfg = GatewayConfig.model_validate({
        "tools": {"r": {}},
        "agents": {"a": {"owner": "o", "risk": "low", "monthly_budget_usd": 1,
                         "allowed_tools": ["r"],
                         "token_sha256": [hashlib.sha256(t.encode()).hexdigest() for t in (old, new)]}},
    })
    assert len(cfg.agents["a"].digests) == 2


# ------------------------------------------------------------ durable state
def test_pending_approvals_survive_a_restart(build_app, audit_path, db_path, h):
    first = build_app(audit_path, db_path)
    approval_id = call(first, support(), "tickets.close", {"ticket_id": "T-7"}).json()["approval_id"]

    restarted = build_app(audit_path, db_path)             # new process, same state files
    state = restarted.get(f"/v1/approvals/{approval_id}", headers=support()).json()
    assert state["status"] == "pending" and state["arguments"] == {"ticket_id": "T-7"}

    done = restarted.post(f"/v1/approvals/{approval_id}/decision",
                          headers=h("ana@example.com", "approver"), json={"approve": True})
    assert done.json()["result"] == {"ticket_id": "T-7", "status": "closed"}


def test_retirement_and_spend_survive_a_restart(build_app, audit_path, db_path, h):
    first = build_app(audit_path, db_path)
    ops = h("sec@example.com", "operator")
    first.post("/v1/agents/support-agent/retire", headers=ops, json={})
    heavy = {"model": "large-model", "input_tokens": 4_000_000, "output_tokens": 0}   # $12 > $10
    call(first, billing(), "tickets.read", {"ticket_id": "T-1"}, usage=heavy)

    restarted = build_app(audit_path, db_path)
    assert call(restarted, support(), "tickets.read", {"ticket_id": "T-1"}).json()["reason"] == "agent_retired"
    assert call(restarted, billing(), "tickets.read", {"ticket_id": "T-1"}).json()["reason"] == "budget_exceeded"
    assert restarted.post("/v1/agents/support-agent/resume", headers=ops, json={}).status_code == 409


def test_dual_control_votes_survive_a_restart(build_app, audit_path, db_path, h):
    first = build_app(audit_path, db_path)
    approval_id = call(first, billing(), "payments.refund", {"order_id": "O-1", "amount": 150},
                       on_behalf_of="alice@example.com").json()["approval_id"]
    first.post(f"/v1/approvals/{approval_id}/decision", headers=h("ana@example.com", "approver"),
               json={"approve": True})

    restarted = build_app(audit_path, db_path)
    state = restarted.get(f"/v1/approvals/{approval_id}", headers=billing()).json()
    assert state["approvals_received"] == 1 and state["status"] == "pending"
    done = restarted.post(f"/v1/approvals/{approval_id}/decision",
                          headers=h("bo@example.com", "approver"), json={"approve": True})
    assert done.json()["status"] == "approved"


def test_audit_chain_continues_across_restarts(build_app, audit_path, db_path, h):
    first = build_app(audit_path, db_path)
    call(first, support(), "shell.exec", {})
    restarted = build_app(audit_path, db_path)
    call(restarted, support(), "shell.exec", {})
    assert restarted.get("/v1/audit/verify", headers=h("a@example.com", "auditor")).json()["ok"] is True
