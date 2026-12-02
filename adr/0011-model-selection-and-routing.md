# ADR 0011: Choose the smallest model that clears the evaluation bar; route by need; pin versions

- Status: accepted
- Date: 2026-12-01

## Context

Model choice drives cost, latency, quality, data residency and vendor risk. Choosing the largest available model "to be safe" multiplies cost for no measured gain; choosing the cheapest without evidence risks silent quality loss. Models also change underneath a fixed name.

## Decision

1. **Evidence first.** For each task, run the evaluation suite on candidate models and pick the **smallest and cheapest model that meets the quality, safety and latency thresholds**. Record the comparison.
2. **Route, do not standardise on one model.** Simple or high-volume steps use a small model; hard or ambiguous steps escalate to a larger one on a defined trigger (low confidence, validation failure, complexity score). Routing rules are configuration, and are themselves evaluated.
3. **Pin versions.** Production references an exact model version. Replacing a model or provider is a change that triggers re-evaluation (see ADR 0012).
4. **Constrain by data policy.** Residency, retention and provider terms are hard filters applied before cost and quality.
5. **Plan for failure.** Define a fallback model or provider for availability, evaluated to the same bar, or an explicit degraded mode.
6. **Meter everything.** Per-agent token and cost attribution is required, because routing only pays off if it is measured.

## Alternatives considered

- **One flagship model everywhere.** Simple, expensive, and still needs evaluation.
- **Always the cheapest model.** Saves money until quality regressions reach users.

## Consequences

- Lower unit cost with documented quality, and a defensible answer to "why this model?".
- More moving parts: a router, multiple evaluations and per-model pricing in the metering table (already supported by the gateway's price table).
- Requires the evaluation harness to cover each routed path, including the escalation trigger.
