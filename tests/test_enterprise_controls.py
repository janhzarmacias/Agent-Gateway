"""Argument rules, dual control, delegation and segregation of duties, end to end."""

from conftest import LEGACY_ADMIN, billing, call, support

ANA = ("ana@example.com", "approver")
BO = ("bo@example.com", "approver")


def decide(client, headers, approval_id, approve=True):
    return client.post(f"/v1/approvals/{approval_id}/decision", headers=headers, json={"approve": approve})


def refund(client, amount, user="alice@example.com", **extra):
    return call(client, billing(), "payments.refund", {"order_id": "O-1", "amount": amount},
                on_behalf_of=user, **extra)


def credit(client, amount):
    return call(client, support(), "credits.issue", {"account_id": "A-1", "amount": amount})


# ------------------------------------------------------------ argument rules
def test_credit_is_graded_by_amount(client):
    small = credit(client, 20)
    assert small.status_code == 200 and small.json()["result"]["credited"] == 20

    mid = credit(client, 50)
    assert mid.status_code == 202 and mid.json()["reason"] == "argument_rule_approval:credit-over-25"

    big = credit(client, 150)
    assert big.status_code == 403 and big.json()["reason"] == "argument_rule:credit-over-100"


def test_omitting_or_mistyping_the_amount_cannot_dodge_the_limit(client):
    assert call(client, support(), "credits.issue", {"account_id": "A-1"}).status_code == 403
    assert call(client, support(), "credits.issue", {"account_id": "A-1", "amount": "1000"}).status_code == 403
    assert call(client, support(), "credits.issue", {"account_id": "A-1", "amount": True}).status_code == 403


def test_refund_ceiling_denies_outright(client):
    r = refund(client, 600)
    assert r.status_code == 403 and r.json()["reason"] == "argument_rule:refund-over-500"


# ----------------------------------------------------------------- delegation
def test_refund_requires_a_user_context(client):
    r = call(client, billing(), "payments.refund", {"order_id": "O-1", "amount": 10})
    assert r.status_code == 403 and r.json()["reason"] == "delegation_required"


def test_user_context_is_carried_into_the_approval_and_audit(client, audit_path):
    approval_id = refund(client, 40).json()["approval_id"]
    state = client.get(f"/v1/approvals/{approval_id}", headers=billing()).json()
    assert state["on_behalf_of"] == "alice@example.com"
    assert "alice@example.com" in audit_path.read_text()


def test_approver_cannot_approve_an_action_taken_on_their_own_behalf(client, h):
    approval_id = refund(client, 40, user="ana@example.com").json()["approval_id"]
    r = decide(client, h(*ANA), approval_id)
    assert r.status_code == 403 and r.json()["detail"] == "segregation_of_duties"
    assert decide(client, h(*BO), approval_id).status_code == 200   # someone else can


# --------------------------------------------------------------- dual control
def test_large_refund_needs_two_distinct_verified_approvers(client, h):
    created = refund(client, 150)
    assert created.status_code == 202 and created.json()["approvals_required"] == 2
    approval_id = created.json()["approval_id"]

    first = decide(client, h(*ANA), approval_id)
    assert first.status_code == 200
    assert first.json()["status"] == "pending" and first.json()["approvals_received"] == 1
    assert first.json()["result"] is None                       # nothing ran yet

    assert decide(client, h(*ANA), approval_id).status_code == 409   # same person twice does not count

    second = decide(client, h(*BO), approval_id)
    assert second.status_code == 200 and second.json()["status"] == "approved"
    assert second.json()["result"] == {"order_id": "O-1", "refunded": 150}
    assert sorted(second.json()["approvers"]) == ["ana@example.com", "bo@example.com"]


def test_a_legacy_shared_token_cannot_satisfy_dual_control(client):
    approval_id = refund(client, 150).json()["approval_id"]
    r = decide(client, LEGACY_ADMIN, approval_id)
    assert r.status_code == 403 and r.json()["detail"] == "verified_identity_required"


def test_one_rejection_ends_a_dual_control_request(client, h):
    approval_id = refund(client, 150).json()["approval_id"]
    decide(client, h(*ANA), approval_id)
    assert decide(client, h(*BO), approval_id, approve=False).status_code == 200
    state = client.get(f"/v1/approvals/{approval_id}", headers=billing()).json()
    assert state["status"] == "rejected" and state["result"] is None


def test_suspension_between_votes_stops_the_action(client, h):
    approval_id = refund(client, 150).json()["approval_id"]
    decide(client, h(*ANA), approval_id)
    client.post("/v1/agents/billing-agent/suspend", headers=h("sec@example.com", "operator"), json={})
    r = decide(client, h(*BO), approval_id)
    assert r.status_code == 409 and "agent_suspended" in r.json()["detail"]
