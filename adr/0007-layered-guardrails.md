# ADR 0007: Layered guardrails, with authority over actions held by deterministic controls

- Status: accepted
- Date: 2026-12-01

## Context

"Guardrails" covers very different mechanisms: content filters, prompt instructions, classifiers for prompt injection, output validation, permission checks on tools. They do not offer the same guarantee. A classifier is probabilistic and can be evaded; a permission check is deterministic.

## Decision

Use defence in depth, and assign each layer the job it can actually do:

| Layer | Examples | Guarantee | Used for |
|---|---|---|---|
| Input | Injection and PII screening, size limits | Probabilistic | Reducing exposure, never as the only control |
| Model and prompt | Safety tuning, system instructions | Probabilistic | Shaping normal behaviour |
| **Action (tool call)** | Authentication, allow-lists, argument rules, approvals, budgets | **Deterministic** | **Authorisation of anything with side effects** |
| Output | Schema validation, groundedness and PII checks | Mixed | Quality and leakage control before results reach users |
| Detection and response | Audit trail, anomaly alerts, kill switch | Detective | Catching what the other layers missed |

Rule: **anything that changes the world is authorised by the deterministic action layer** (the gateway), never by a prompt or a classifier alone. Probabilistic layers are measured with evals and treated as risk reduction, not as a boundary.

## Alternatives considered

- **Rely on prompt instructions.** Not enforceable under injection.
- **Rely on a single classifier or vendor filter.** Useful, but one bypass removes the entire defence.

## Consequences

- Clear ownership: the action layer belongs to platform and security; content layers can differ per use case.
- The effectiveness of probabilistic layers must be measured in the evaluation harness (injection and leakage cases), not assumed.
- Some residual risk always remains for actions the agent is legitimately allowed to take; approvals and argument limits address that part.
