# Operations: SLOs, alerts and runbooks

## Service level indicators

| SLI | Definition | Suggested SLO (to validate) |
|---|---|---|
| Availability | Share of tool-call requests that get a decision (not a 5xx) | 99.9 percent monthly |
| Decision latency | Gateway time per call, excluding the tool | p95 under 50 ms |
| Approval latency | Time from `approval.requested` to a decision | Median under 30 minutes in business hours |
| Audit integrity | `verify` returns ok | 100 percent; any failure is an incident |

## What to alert on

| Signal | Why it matters | Action |
|---|---|---|
| Spike in `tool_call.denied` for one agent | Possible prompt injection or a misconfigured agent | Review, consider suspend |
| `auth.failed` bursts | Credential guessing or a leaked token | Rotate token, suspend agent |
| Agent at 80 percent of monthly budget | Runaway loop or growth | Notify owner |
| Approval older than half its TTL | Request about to expire unseen | Page approver group |
| `verify` reports a bad sequence | Audit tampering or corruption | Security incident, see runbook 3 |
| Agent executes a tool it never used before | Behaviour change | Review |

## Runbooks

### 1. Contain a misbehaving agent

1. Suspend: `POST /v1/agents/<id>/suspend` with `{"actor": "<you>", "note": "<reason>"}`.
2. Check pending approvals: `GET /v1/approvals`. Anything for that agent can no longer execute (it is re-checked at approval time).
3. Review the agent's recent events in the audit log; confirm the record with `GET /v1/audit/verify`.
4. Decide: fix and `resume`, or `retire` if it should not run again.
5. Record the incident, owner and follow-up. Recovery is approved by the agent owner and security, not by the agent.

### 2. Budget exhausted

1. Confirm via `GET /v1/agents/<id>/usage` (spend, executed, denied, cost per executed call).
2. If legitimate growth, raise `monthly_budget_usd` through a reviewed policy change.
3. If abnormal, treat as runbook 1.

### 3. Audit verification fails

1. Stop trusting the affected range; preserve the file and any copies.
2. Compare against the externally anchored head hash and the write-once copy to find the first divergence (`first_bad_seq`).
3. Treat as a security incident: determine whether it is corruption or tampering, and who had write access.

### 4. Onboard an agent

1. Open a pull request adding the agent to the policy: owner, risk class, allow-list, approval list, budget, token digest.
2. Review by the owner and security; risk class decides how many tools need approval.
3. Deploy; the new agent appears in the usage report with its owner and risk.

### 5. Retire an agent

1. Confirm the business owner agrees (or ownership was lost).
2. `POST /v1/agents/<id>/retire`; all later calls are denied and it cannot be resumed.
3. Remove its credentials and its policy entry in a follow-up change; keep the audit history under the retention rules.

## Change management

Changes that can alter an agent's behaviour or reach (new tools, a new model, wider permissions, a higher budget) go through the policy pull request and need review proportional to risk. Evaluate an agent again when its model or instructions change. The agent evaluation harness that would gate this in CI is on the roadmap.
