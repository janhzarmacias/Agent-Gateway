# ADR 0002: Risk-based human approval with frozen arguments

- Status: accepted
- Date: 2026-12-01

## Context

Some agent actions are irreversible or costly. A human should decide those. Asking a human to approve everything trains them to click without reading, which removes the protection while keeping the delay.

## Decision

1. Approval is required when policy says so for an agent and tool (`approval_required`) or when the tool itself is classified high risk. Everything else the agent is allowed to do runs without a human.
2. When approval is needed the gateway stores the tool name and a copy of the arguments, returns `202` with an `approval_id`, and executes nothing.
3. On approval the gateway executes the **stored** arguments, never anything the agent sends afterwards.
4. Approvals expire (default 15 minutes), can be decided once, and policy is **re-evaluated at approval time**, so a suspended or retired agent, or one that has exhausted its budget, cannot have a stale approval executed.
5. Approvals use an admin credential that agents do not hold, so an agent cannot approve itself.

## Alternatives considered

- **Approve everything.** Safe on paper, ignored in practice (approval fatigue).
- **Approve nothing, rely on audit.** Detection after the damage; unacceptable for irreversible actions.
- **Agent re-submits the call after approval.** Opens a time-of-check/time-of-use gap: the second call can differ from what the human saw.

## Consequences

- The approver's decision is bound to exact arguments. Auditing is straightforward.
- The agent must handle an asynchronous flow (poll `GET /v1/approvals/:id` or be notified).
- Approver identity is currently an asserted name behind one admin credential. A production version needs per-approver identity (OIDC) and, for the riskiest actions, two-person approval.
