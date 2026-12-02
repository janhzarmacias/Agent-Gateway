# Requirements

## Scope

In scope: mediating tool calls made by AI agents, approvals, agent lifecycle, cost control and audit.
Out of scope: the agents themselves, model hosting, content safety filtering, the tool backends.

## Use cases

| ID | Use case | Actor | Outcome |
|---|---|---|---|
| UC1 | Low-risk tool call | Agent | Executes immediately if allow-listed |
| UC2 | Consequential tool call | Agent, human approver | Held until a human approves the exact arguments |
| UC3 | Contain a misbehaving agent | Security / owner | Agent blocked immediately, pending approvals revoked |
| UC4 | Investigate what happened | Auditor | Verifiable, ordered record of decisions |
| UC5 | Control spend | Finance / owner | Per-agent spend, hard monthly cap, cost per executed call |
| UC6 | Retire an agent | Owner | Execution disabled permanently |

## Functional requirements

| ID | Requirement | Verified by |
|---|---|---|
| FR1 | Every tool call is authenticated to one agent | `test_api` identity tests |
| FR2 | Default deny: unknown agents, tools and unlisted permissions are refused | `test_engine`, `test_api` |
| FR3 | Policy-flagged and high-risk tools require human approval before execution | `test_api` approval tests |
| FR4 | The approved arguments are exactly those that run | frozen-argument design, approval tests |
| FR5 | Approvals expire, are single use and are re-checked at execution | expiry and suspension tests |
| FR6 | Agents can be suspended, resumed and permanently retired, with the actor recorded | lifecycle tests |
| FR7 | Spend is metered per agent and capped monthly | budget tests |
| FR8 | Every decision is audited; tampering is detectable | `test_audit` |
| FR9 | Raw arguments are not stored in the audit trail | audit privacy test |

## Quality attribute scenarios

Targets are **design targets to validate**, not measured results.

| Attribute | Scenario | Target |
|---|---|---|
| Security | An injected agent requests a tool outside its allow-list | Refused with no side effect, 100 percent |
| Security | An agent tries to approve its own request | Refused; admin credential required |
| Integrity | A record in the audit file is edited or removed | Detected by `verify`, first bad sequence reported |
| Containment | Security suspends an agent during an incident | New calls blocked on the next request; pending approvals cannot execute |
| Performance | A low-risk call passes through the gateway | Added latency small relative to the tool call; p95 target under 50 ms excluding the tool (to be measured) |
| Availability | One gateway replica fails | No loss of control: calls fail closed. Target 99.9 percent monthly once state is shared |
| Fail mode | The gateway is unreachable | Agents cannot act. Fail closed is the intended behaviour |
| Cost | An agent loops | Stopped by the monthly budget; kill switch available |
| Auditability | An auditor asks who approved a refund | Answer from the log: approver, time, argument digest |
| Operability | A new agent is onboarded | One reviewed policy change, no code change |

## Constraints and assumptions

- The gateway must be the only network path from agents to tools (see [deployment](deployment.md)).
- Approver identity is verified through OIDC JWTs with roles (ADR 0014); the legacy shared token should be disabled in production.
- State is durable in SQLite (ADR 0013); shared state (Postgres) is a requirement for more than one replica.
