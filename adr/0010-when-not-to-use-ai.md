# ADR 0010: A written "AI fit check" before building, and a standing list of cases where we do not use AI

- Status: accepted
- Date: 2026-12-01

## Context

The costliest agent projects are the ones that should not have been AI projects. Knowing what **not** to build with AI is part of the architect's job, and it needs to be written down so that it can be applied consistently, not renegotiated per project.

## Decision

Every proposed use case passes an AI fit check recorded in its design. Default to **no AI** when any of these hold:

1. **A deterministic rule or query solves it.** If the logic can be written down and tested, use code. It is cheaper, faster and reproducible.
2. **The cost of an undetected error is high and checking is as expensive as doing.** If a person must redo the work to trust it, there is no saving.
3. **The decision must be explainable and reproducible by law or contract.** Probabilistic output alone does not meet that bar; use AI only to assist a human who owns the decision.
4. **There is no reliable ground truth to evaluate against.** If success cannot be measured, regressions cannot be caught.
5. **Data is missing, restricted or of poor quality.** A model does not repair the data problem; see the grounding data checks in the requirements.
6. **Latency or unit cost cannot absorb a model call.** High-volume, low-margin paths often cannot.
7. **The task is irreversible and has no approval point.** Do not give an agent unreviewed authority over actions that cannot be undone.

Proceed with AI when the task is language- or judgement-heavy, tolerates some error, can be evaluated, and delivers value that exceeds the total cost of ownership (see the [business case](../docs/business-case.md)).

## Alternatives considered

- **Decide case by case without criteria.** Outcomes depend on enthusiasm and seniority of the proposer.
- **Block AI by default.** Wastes real opportunities.

## Consequences

- Fewer, better AI projects, with a recorded reason for each "no".
- A shared language for explaining a "no" to a sponsor: it names the criterion, not a preference.
- The check is revisited when conditions change (new data, cheaper models, new regulation).
