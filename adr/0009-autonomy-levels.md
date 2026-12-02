# ADR 0009: Explicit autonomy levels, earned with evidence

- Status: accepted
- Date: 2026-12-01

## Context

"How autonomous should this agent be?" is usually answered by intuition. We need a shared scale so owners, security and the business talk about the same thing, and so promotion to more autonomy rests on evidence.

## Decision

Classify each agent on this scale and enforce it in the gateway policy:

| Level | Name | Agent may | Gateway configuration |
|---|---|---|---|
| L0 | Advise | Suggest only; no tools | Empty allow-list |
| L1 | Read | Use read-only tools | Low-risk read tools only |
| L2 | Act, low impact | Perform reversible, low-impact writes | Low and medium tools allowed; budget and limits |
| L3 | Act with approval | Prepare consequential actions; a human approves each | High-risk tools or `approval_required`; dual control for critical |
| L4 | Act, reviewed afterwards | Execute consequential actions autonomously with post-hoc review | Exception only; requires evidence and an explicit owner sign-off |

Rules:

- New agents start at L0 or L1.
- Promotion needs an owner decision plus evidence: evaluation results at or above threshold, a clean period in production and a completed containment drill.
- Demotion is immediate on an incident (suspend, then resume at a lower level).
- The level is recorded in the agent inventory next to the owner and risk class.

## Alternatives considered

- **Per-team judgement.** Inconsistent and hard to audit.
- **Only two states (human in the loop or not).** Too coarse; hides the large gap between reversible and irreversible actions.

## Consequences

- A common vocabulary for governance reviews and for the roadmap.
- Approval load is concentrated where it reduces risk (L3), and routine work (L1, L2) stays fast.
- L4 is deliberately hard to reach; most enterprise use cases settle at L2 or L3.
