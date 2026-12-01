import json

from conftest import ADMIN, billing, support

MONTH = 31 * 24 * 3600


def call(client, headers, tool, arguments=None, **extra):
    return client.post(
        "/v1/tool-calls",
        headers=headers,
        json={"tool": tool, "arguments": arguments or {}, **extra},
    )


# ---------------------------------------------------------------- identity
def test_missing_or_wrong_credentials_are_rejected(client):
    assert client.post("/v1/tool-calls", json={"tool": "tickets.read"}).status_code == 401
    r = call(client, support("wrong-token"), "tickets.read", {"ticket_id": "T-1"})
    assert r.status_code == 401


def test_token_of_another_agent_does_not_work(client):
    headers = {"Authorization": "Bearer demo-token-billing", "X-Agent-Id": "support-agent"}
    assert call(client, headers, "tickets.read", {"ticket_id": "T-1"}).status_code == 401


# ------------------------------------------------------- allow / deny paths
def test_permitted_low_risk_call_executes(client):
    r = call(client, support(), "tickets.read", {"ticket_id": "T-1"})
    assert r.status_code == 200
    body = r.json()
    assert body["decision"] == "allowed" and body["result"]["ticket_id"] == "T-1"


def test_tool_outside_allow_list_is_denied(client):
    r = call(client, support(), "payments.refund", {"order_id": "O-1", "amount": 5})
    assert r.status_code == 403 and r.json()["reason"] == "tool_not_permitted"


def test_unknown_tool_is_denied(client):
    r = call(client, support(), "shell.exec", {"cmd": "rm -rf /"})
    assert r.status_code == 403 and r.json()["reason"] == "unknown_tool"


def test_invalid_arguments_are_rejected_before_any_approval_is_created(client):
    r = call(client, billing(), "payments.refund", {"order_id": "O-1", "amount": -5})
    assert r.status_code == 422
    assert client.get("/v1/approvals", headers=ADMIN).json()["pending"] == []


# ---------------------------------------------------------------- approvals
def test_policy_approval_flow_executes_only_after_human_approves(client):
    r = call(client, support(), "tickets.close", {"ticket_id": "T-9"})
    assert r.status_code == 202
    approval_id = r.json()["approval_id"]

    status = client.get(f"/v1/approvals/{approval_id}", headers=support()).json()
    assert status["status"] == "pending" and status["result"] is None

    done = client.post(
        f"/v1/approvals/{approval_id}/decision",
        headers=ADMIN,
        json={"approve": True, "approver": "ana@example.com"},
    )
    assert done.status_code == 200
    assert done.json()["result"] == {"ticket_id": "T-9", "status": "closed"}

    polled = client.get(f"/v1/approvals/{approval_id}", headers=support()).json()
    assert polled["status"] == "approved" and polled["decided_by"] == "ana@example.com"


def test_high_risk_tool_needs_approval_even_when_allow_listed(client):
    r = call(client, billing(), "payments.refund", {"order_id": "O-1", "amount": 40})
    assert r.status_code == 202 and r.json()["reason"] == "high_risk_tool"


def test_rejected_approval_never_executes(client):
    approval_id = call(client, billing(), "payments.refund",
                       {"order_id": "O-1", "amount": 40}).json()["approval_id"]
    client.post(f"/v1/approvals/{approval_id}/decision", headers=ADMIN,
                json={"approve": False, "approver": "ana@example.com", "note": "not justified"})
    state = client.get(f"/v1/approvals/{approval_id}", headers=billing()).json()
    assert state["status"] == "rejected" and state["result"] is None
    usage = client.get("/v1/agents/billing-agent/usage", headers=ADMIN).json()
    assert usage.get("executed", 0) == 0


def test_approval_cannot_be_decided_twice(client):
    approval_id = call(client, support(), "tickets.close", {"ticket_id": "T-1"}).json()["approval_id"]
    body = {"approve": True, "approver": "ana@example.com"}
    assert client.post(f"/v1/approvals/{approval_id}/decision", headers=ADMIN, json=body).status_code == 200
    assert client.post(f"/v1/approvals/{approval_id}/decision", headers=ADMIN, json=body).status_code == 409


def test_expired_approval_cannot_be_approved(client, clock):
    approval_id = call(client, support(), "tickets.close", {"ticket_id": "T-1"}).json()["approval_id"]
    clock.now += 901
    r = client.post(f"/v1/approvals/{approval_id}/decision", headers=ADMIN,
                    json={"approve": True, "approver": "ana@example.com"})
    assert r.status_code == 409 and r.json()["detail"] == "approval_expired"


def test_agents_cannot_read_each_others_approvals(client):
    approval_id = call(client, billing(), "payments.refund",
                       {"order_id": "O-1", "amount": 40}).json()["approval_id"]
    assert client.get(f"/v1/approvals/{approval_id}", headers=support()).status_code == 404


def test_agent_cannot_approve_its_own_request(client):
    approval_id = call(client, support(), "tickets.close", {"ticket_id": "T-1"}).json()["approval_id"]
    r = client.post(f"/v1/approvals/{approval_id}/decision", headers=support(),
                    json={"approve": True, "approver": "support-agent"})
    assert r.status_code == 401


# ---------------------------------------------------- lifecycle / incidents
def test_suspending_an_agent_blocks_new_calls_and_pending_approvals(client):
    approval_id = call(client, support(), "tickets.close", {"ticket_id": "T-1"}).json()["approval_id"]

    s = client.post("/v1/agents/support-agent/suspend", headers=ADMIN,
                    json={"actor": "secops@example.com", "note": "anomalous behaviour"})
    assert s.status_code == 200

    assert call(client, support(), "tickets.read", {"ticket_id": "T-1"}).json()["reason"] == "agent_suspended"

    r = client.post(f"/v1/approvals/{approval_id}/decision", headers=ADMIN,
                    json={"approve": True, "approver": "ana@example.com"})
    assert r.status_code == 409 and "agent_suspended" in r.json()["detail"]


def test_resume_restores_access_but_retire_is_permanent(client):
    client.post("/v1/agents/support-agent/suspend", headers=ADMIN, json={"actor": "a"})
    client.post("/v1/agents/support-agent/resume", headers=ADMIN, json={"actor": "a"})
    assert call(client, support(), "tickets.read", {"ticket_id": "T-1"}).status_code == 200

    client.post("/v1/agents/support-agent/retire", headers=ADMIN, json={"actor": "a"})
    assert call(client, support(), "tickets.read", {"ticket_id": "T-1"}).json()["reason"] == "agent_retired"
    assert client.post("/v1/agents/support-agent/resume", headers=ADMIN,
                       json={"actor": "a"}).status_code == 409


# --------------------------------------------------------------- cost control
def test_usage_is_metered_and_budget_blocks_further_calls(client):
    # billing-agent budget is $10; 3M input tokens on large-model cost $9 per step.
    heavy = {"model": "large-model", "input_tokens": 3_000_000, "output_tokens": 0}
    first = call(client, billing(), "tickets.read", {"ticket_id": "T-1"}, usage=heavy)
    assert first.status_code == 200 and first.json()["cost_usd"] > 9

    second = call(client, billing(), "tickets.read", {"ticket_id": "T-1"}, usage=heavy)
    assert second.status_code == 200  # still under $10 before this call lands
    third = call(client, billing(), "tickets.read", {"ticket_id": "T-1"})
    assert third.status_code == 403 and third.json()["reason"] == "budget_exceeded"

    report = client.get("/v1/agents/billing-agent/usage", headers=ADMIN).json()
    assert report["executed"] == 2 and report["denied"] == 1
    assert report["cost_per_executed_call_usd"] > 9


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


# -------------------------------------------------------------- admin / audit
def test_admin_api_requires_the_admin_token(client):
    assert client.get("/v1/approvals").status_code == 401
    assert client.get("/v1/approvals", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_admin_api_is_disabled_without_a_configured_token(audit_path, clock):
    from fastapi.testclient import TestClient

    from agent_gateway.app import create_app
    from agent_gateway.config import load_config
    from conftest import CONFIG_PATH

    app = create_app(config=load_config(CONFIG_PATH), audit_path=str(audit_path),
                     admin_token=None, clock=clock)
    assert TestClient(app).get("/v1/approvals", headers=ADMIN).status_code == 503


def test_audit_trail_is_complete_verifiable_and_hides_raw_arguments(client, audit_path):
    call(client, support(), "tickets.read", {"ticket_id": "SECRET-123"})
    call(client, support(), "payments.refund", {"order_id": "O-1", "amount": 1})
    approval_id = call(client, support(), "tickets.close", {"ticket_id": "T-1"}).json()["approval_id"]
    client.post(f"/v1/approvals/{approval_id}/decision", headers=ADMIN,
                json={"approve": True, "approver": "ana@example.com"})

    verdict = client.get("/v1/audit/verify", headers=ADMIN).json()
    assert verdict["ok"] is True and verdict["records"] >= 5

    raw = audit_path.read_text()
    assert "SECRET-123" not in raw  # only digests of arguments are stored
    events = [json.loads(line)["event"] for line in raw.splitlines()]
    assert {"tool_call.executed", "tool_call.denied", "approval.requested",
            "approval.approved"} <= set(events)
