# Adoption roadmap, ownership and risks

## Phased roadmap

| Phase | Goal | Scope | Exit criteria |
|---|---|---|---|
| 0. Pilot | Prove the control with low blast radius | 1 or 2 agents, read-only and low-risk tools, example policy hardened | All calls mediated; audit verifies; owners satisfied |
| 1. Approvals | Safely allow consequential actions | High-risk tools with human approval; kill switch drill | Approval latency within target; one containment drill passed |
| 2. Production-ready | Remove single points of failure and weak identity | Shared state (Postgres), persistent audit with anchoring, short-lived agent identity (SSO for approvers and durable local state already exist) | Replica failover tested; no shared admin token |
| 3. Scale | Make onboarding routine | Argument-level policy, telemetry export, eval harness gating changes, self-service onboarding by pull request | New agent onboarded in days without platform-team code changes |

Sequencing rationale: prove value on low risk first, add human control before autonomy, harden identity and state before scaling the estate.

## Ownership (RACI)

R = responsible, A = accountable, C = consulted, I = informed.

| Activity | Agent owner | Platform team | Security | Business owner | Approver group |
|---|---|---|---|---|---|
| Define an agent's tools and risk class | R | C | A | C | I |
| Operate the gateway | I | A, R | C | I | I |
| Approve a consequential action | I | I | I | C | A, R |
| Suspend or retire an agent | R | R | A | I | I |
| Set and review budgets | R | C | I | A | I |
| Review the audit trail | I | C | A, R | I | I |

## Success metrics

- Share of agent tool calls that pass through the gateway (target 100 percent)
- Time to suspend an agent from decision to effect (target: next request)
- Approval latency and share of approvals that are rejected (a very low rejection rate may signal rubber-stamping)
- Cost per executed call, per agent, trending over time
- Time to onboard a new agent
- Audit verification pass rate

## Risk register

| Risk | Likelihood | Impact | Mitigation | Owner |
|---|---|---|---|---|
| Agents reach tools directly, bypassing the gateway | Medium | High | Network policy; credentials held only by the gateway | Platform |
| Approval fatigue leads to rubber-stamping | Medium | High | Approvals only for risk-based tools; track rejection rate | Security |
| Shared admin credential compromised | Low | High | SSO per approver, two-person approval for the riskiest actions | Security |
| Gateway outage blocks business processes | Medium | Medium | Replicas, shared state, fail-closed by design with clear communication | Platform |
| Policy sprawl makes review hard | Medium | Medium | Risk classes, templates, mandatory owners, periodic review | Agent owners |
| Self-reported usage under-states cost | Medium | Low | Route model calls through the gateway | Platform |
| Over-trusting the gateway as the only safeguard | Medium | High | Layer content safeguards and evaluation; see the threat model | Architect |
