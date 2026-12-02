import json

from conftest import LEGACY_ADMIN, billing, call, support, triage

MONTH = 31 * 24 * 3600
ANA = ("ana@example.com", "approver")
OPS = ("sec@example.com", "operator")
AUD = ("audit@example.com", "auditor")


def decide(client, headers, approval_id, approve=True, **extra):
    return client.post(f"/v1/approvals/{approval_id}/decision", headers=headers,
                       json={"approve": approve, **extra})


def refund(client, amount=40, user="alice@example.com"):
    return call(client, billing(), "payments.refund", {"order_id": "O-1", "amount": amount},
                on_behalf_of=user)


# ---------------------------------------------------------------- identity
def test_missing_or_wrong_credentials_are_rejected(client):
    assert client.post("/v1/tool-calls", json={"tool": "tickets.read"}).status_code == 401
    assert call(client, support("wrong-token"), "tickets.read", {"ticket_id": "T-1"}).status_code == 401


def test_token_of_another_agent_does_not_work(client):
    headers = {"Authorization": "Bearer demo-token-billing", "X-Agent-Id": "support-agent"}
    assert call(client, headers, "tickets.read", {"ticket_id": "T-1"}).status_code == 401


# ------------------------------------------------------- allow / deny paths
def test_permitted_low_risk_call_executes(client):
    r = call(client, support(), "tickets.read", {"ticket_id": "T-1"})
    assert r.status_code == 200
    assert r.json()["decision"] == "allowed" and r.json()["result"]["ticket_id"] == "T-1"


def test_read_only_agent_cannot_write(client):
    assert call(client, triage(), "tickets.read", {"ticket_id": "T-1"}).status_code == 200
    r = call(client, triage(), "tickets.comment", {"ticket_id": "T-1", "comment": "x"})
    assert r.status_code == 403 and r.json()["reason"] == "tool_not_permitted"


def test_tool_outside_allow_list_is_denied(client):
    r = call(client, support(), "payments.refund", {"order_id": "O-1", "amount": 5})
    assert r.status_code == 403 and r.json()["reason"] == "tool_not_permitted"


def test_unknown_tool_is_denied(client):
    r = call(client, support(), "shell.exec", {"cmd": "rm -rf /"})
    assert r.status_code == 403 and r.json()["reason"] == "unknown_tool"


def test_invalid_arguments_are_rejected_before_any_approval_is_created(client, h):
    assert refund(client, amount=-5).status_code == 422
    assert client.get("/v1/approvals", headers=h(*ANA)).json()["pending"] == []


# ---------------------------------------------------------------- approvals
def test_policy_approval_flow_executes_only_after_a_verified_human_approves(client, h):
    r = call(client, support(), "tickets.close", {"ticket_id": "T-9"})
    assert r.status_code == 202
    approval_id = r.json()["approval_id"]

    pending = client.get(f"/v1/approvals/{approval_id}", headers=support()).json()
    assert pending["status"] == "pending" and pending["result"] is None

    done = decide(client, h(*ANA), approval_id)
    assert done.status_code == 200
    assert done.json()["result"] == {"ticket_id": "T-9", "status": "closed"}
    assert done.json()["decided_by"] == "ana@example.com"   # proven by the token, not asserted

    polled = client.get(f"/v1/approvals/{approval_id}", headers=support()).json()
    assert polled["status"] == "approved"


def test_high_risk_tool_needs_approval_even_when_allow_listed(client):
    r = refund(client)
    assert r.status_code == 202 and r.json()["reason"] == "high_risk_tool"
    assert r.json()["approvals_required"] == 1


def test_rejected_approval_never_executes(client, h):
    approval_id = refund(client).json()["approval_id"]
    decide(client, h(*ANA), approval_id, approve=False, note="not justified")
    state = client.get(f"/v1/approvals/{approval_id}", headers=billing()).json()
    assert state["status"] == "rejected" and state["result"] is None
    usage = client.get("/v1/agents/billing-agent/usage", headers=h(*OPS)).json()
    assert usage.get("executed", 0) == 0


def test_approval_cannot_be_decided_twice(client, h):
    approval_id = call(client, support(), "tickets.close", {"ticket_id": "T-1"}).json()["approval_id"]
    assert decide(client, h(*ANA), approval_id).status_code == 200
    assert decide(client, h(*ANA), approval_id).status_code == 409


def test_expired_approval_cannot_be_approved(client, clock, h):
    approval_id = call(client, support(), "tickets.close", {"ticket_id": "T-1"}).json()["approval_id"]
    clock.now += 901
    r = decide(client, h(*ANA), approval_id)
    assert r.status_code == 409 and r.json()["detail"] == "approval_expired"


def test_agents_cannot_read_each_others_approvals(client):
    approval_id = refund(client).json()["approval_id"]
    assert client.get(f"/v1/approvals/{approval_id}", headers=support()).status_code == 404


def test_an_agent_credential_cannot_approve(client):
    approval_id = call(client, support(), "tickets.close", {"ticket_id": "T-1"}).json()["approval_id"]
    r = decide(client, support(), approval_id)
    assert r.status_code == 401


# ------------------------------------------------------------ roles
def test_roles_limit_what_each_human_can_do(client, h):
    approval_id = call(client, support(), "tickets.close", {"ticket_id": "T-1"}).json()["approval_id"]

    assert decide(client, h(*AUD), approval_id).status_code == 403           # auditor cannot approve
    assert decide(client, h(*OPS), approval_id).status_code == 403           # operator cannot approve
    assert client.post("/v1/agents/support-agent/suspend", headers=h(*ANA), json={}).status_code == 403
    assert client.get("/v1/agents/support-agent/usage", headers=h(*ANA)).status_code == 403
    assert client.get("/v1/audit/verify", headers=h(*ANA)).status_code == 403

    assert client.get("/v1/audit/verify", headers=h(*AUD)).status_code == 200
    assert client.get("/v1/agents/support-agent/usage", headers=h(*OPS)).status_code == 200
    assert client.get("/v1/approvals", headers=h("x@example.com", "admin")).status_code == 200


def test_unauthenticated_admin_calls_are_rejected(client):
    assert client.get("/v1/approvals").status_code == 401
    assert client.get("/v1/approvals", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_admin_api_is_disabled_without_any_human_authentication(build_app, audit_path, db_path):
    bare = build_app(audit_path, db_path, admin_token=None, verifier=False)
    assert bare.get("/v1/approvals", headers=LEGACY_ADMIN).status_code == 503


def test_legacy_admin_token_still_works_but_is_unverified(client):
    approval_id = call(client, support(), "tickets.close", {"ticket_id": "T-1"}).json()["approval_id"]
    r = decide(client, LEGACY_ADMIN, approval_id, approver="ana")
    assert r.status_code == 200 and r.json()["decided_by"] == "admin-token:ana"


# ---------------------------------------------------- lifecycle / incidents
def test_suspending_an_agent_blocks_new_calls_and_pending_approvals(client, h):
    approval_id = call(client, support(), "tickets.close", {"ticket_id": "T-1"}).json()["approval_id"]

    s = client.post("/v1/agents/support-agent/suspend", headers=h(*OPS),
                    json={"note": "anomalous behaviour"})
    assert s.status_code == 200

    assert call(client, support(), "tickets.read", {"ticket_id": "T-1"}).json()["reason"] == "agent_suspended"

    r = decide(client, h(*ANA), approval_id)
    assert r.status_code == 409 and "agent_suspended" in r.json()["detail"]


def test_resume_restores_access_but_retire_is_permanent(client, h):
    ops = h(*OPS)
    client.post("/v1/agents/support-agent/suspend", headers=ops, json={})
    client.post("/v1/agents/support-agent/resume", headers=ops, json={})
    assert call(client, support(), "tickets.read", {"ticket_id": "T-1"}).status_code == 200

    client.post("/v1/agents/support-agent/retire", headers=ops, json={})
    assert call(client, support(), "tickets.read", {"ticket_id": "T-1"}).json()["reason"] == "agent_retired"
    assert client.post("/v1/agents/support-agent/resume", headers=ops, json={}).status_code == 409


# --------------------------------------------------------------- cost control
def test_usage_is_metered_and_budget_blocks_further_calls(client, h):
    # billing-agent budget is $10; 3M input tokens on large-model cost $9 per step.
    heavy = {"model": "large-model", "input_tokens": 3_000_000, "output_tokens": 0}
    first = call(client, billing(), "tickets.read", {"ticket_id": "T-1"}, usage=heavy)
    assert first.status_code == 200 and first.json()["cost_usd"] > 9

    second = call(client, billing(), "tickets.read", {"ticket_id": "T-1"}, usage=heavy)
    assert second.status_code == 200  # still under $10 before this call lands
    third = call(client, billing(), "tickets.read", {"ticket_id": "T-1"})
    assert third.status_code == 403 and third.json()["reason"] == "budget_exceeded"

    report = client.get("/v1/agents/billing-agent/usage", headers=h(*OPS)).json()
    assert report["executed"] == 2 and report["denied"] == 1
    assert report["cost_per_executed_call_usd"] > 9
    assert report["autonomy"] == "L3"


def test_budget_resets_each_month(client, clock):
    heavy = {"model": "large-model", "input_tokens": 4_000_000, "output_tokens": 0}  # $12
    call(client, billing(), "tickets.read", {"ticket_id": "T-1"}, usage=heavy)
    assert call(client, billing(), "tickets.read", {"ticket_id": "T-1"}).status_code == 403
    clock.now += MONTH
    assert call(client, billing(), "tickets.read", {"ticket_id": "T-1"}).status_code == 200


def test_unknown_model_in_usage_is_rejected(client):
    r = call(client, support(), "tickets.read", {"ticket_id": "T-1"},
             usage={"model": "mystery", "input_tokens": 1, "output_tokens": 1})
    assert r.status_code == 422


# --------------------------------------------------------------- rate limits
def test_rate_limit_is_per_agent_and_recovers(client, clock):
    for _ in range(60):
        assert call(client, support(), "tickets.read", {"ticket_id": "T-1"}).status_code == 200
    blocked = call(client, support(), "tickets.read", {"ticket_id": "T-1"})
    assert blocked.status_code == 429 and blocked.json()["reason"] == "rate_limited"
    assert int(blocked.headers["Retry-After"]) >= 1

    assert call(client, triage(), "tickets.read", {"ticket_id": "T-1"}).status_code == 200  # other agent
    clock.now += 2
    assert call(client, support(), "tickets.read", {"ticket_id": "T-1"}).status_code == 200


# ------------------------------------------------------------ audit / metrics
def test_audit_trail_is_complete_verifiable_and_hides_raw_arguments(client, audit_path, h):
    call(client, support(), "tickets.read", {"ticket_id": "SECRET-123"})
    call(client, support(), "payments.refund", {"order_id": "O-1", "amount": 1})
    approval_id = call(client, support(), "tickets.close", {"ticket_id": "T-1"}).json()["approval_id"]
    decide(client, h(*ANA), approval_id)

    verdict = client.get("/v1/audit/verify", headers=h(*AUD)).json()
    assert verdict["ok"] is True and verdict["records"] >= 6

    raw = audit_path.read_text()
    assert "SECRET-123" not in raw  # only digests of arguments are stored
    records = [json.loads(line) for line in raw.splitlines()]
    assert {"tool_call.executed", "tool_call.denied", "approval.requested", "approval.vote",
            "approval.approved"} <= {r["event"] for r in records}
    assert any(r.get("approver") == "ana@example.com" for r in records)

    head = client.get("/v1/audit/head", headers=h(*AUD)).json()
    assert head["seq"] == len(records) and head["hash"] == records[-1]["hash"]


def test_metrics_endpoint_exposes_prometheus_text(client, h):
    call(client, support(), "tickets.read", {"ticket_id": "T-1"})
    call(client, support(), "shell.exec", {})
    call(client, support(), "tickets.close", {"ticket_id": "T-1"})

    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers=h(*ANA)).status_code == 403

    text = client.get("/metrics", headers=h(*AUD)).text
    assert 'gateway_tool_calls_total{agent="support-agent",outcome="executed"} 1' in text
    assert 'gateway_tool_calls_total{agent="support-agent",outcome="denied"} 1' in text
    assert 'gateway_agent_status{agent="support-agent",status="active"} 1' in text
    assert "gateway_pending_approvals 1" in text
    assert 'gateway_budget_usd{agent="billing-agent"} 10.0' in text
