# ADR 0005: Deterministic workflow by default, agent only where the path cannot be enumerated

- Status: accepted
- Date: 2026-12-01

## Context

"Agent" has become the default answer to every automation request. An agent loop (model decides the next step, calls tools, repeats) is flexible but slower, costlier, harder to test and harder to audit than a fixed sequence of steps. Many problems described as agent problems are workflows with one or two fuzzy steps.

## Decision

Use the least autonomous design that solves the problem:

1. **Plain code or rules** when the logic is fully specified.
2. **Deterministic workflow with model-assisted steps** (classify, extract, draft, summarise) when the sequence is known and only some steps need language understanding. The workflow, not the model, decides what happens next.
3. **Agent loop** only when the sequence of actions depends on intermediate results in ways that cannot be listed in advance, and the cost of a wrong step is bounded by the controls around it.

A use case moves up one level only when it fails an explicit check:

| Question | If the answer is yes, prefer |
|---|---|
| Can the steps and their order be written down today? | Workflow |
| Is a wrong or repeated step expensive or irreversible? | Workflow, or agent behind approvals |
| Must the result be reproducible for audit or legal reasons? | Workflow |
| Is there a hard latency or per-request cost ceiling? | Workflow |
| Does the task need open-ended exploration (research, triage, diagnosis)? | Agent |

## Alternatives considered

- **Agent for everything.** Fast to prototype, expensive to operate and to defend in an audit.
- **Never use agents.** Leaves genuinely open-ended work (investigation, multi-source research) unsolved.

## Consequences

- A written fit check before building, which becomes part of the design record.
- Many "agents" ship as workflows with model steps; they are cheaper, faster and easier to evaluate.
- Where an agent is justified, it runs under the controls in the other ADRs (gateway, autonomy level, evals).
