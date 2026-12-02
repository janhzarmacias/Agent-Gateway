# ADR 0012: Evaluation-gated releases

- Status: accepted
- Date: 2026-12-01

## Context

Agent behaviour changes when the model, prompt, tools, retrieval data or policy changes, often without any code diff. Teams that ship these changes without measurement find regressions in production. Microsoft's operational guidance makes the same point: model replacements, instruction updates and expanded permissions can change outputs and should trigger re-evaluation proportional to impact.

## Decision

Any change that can alter agent behaviour must pass an automated evaluation gate before release:

1. Each agent has an **evaluation suite**: representative cases, adversarial and safety cases, and critical cases that must never regress.
2. The suite measures **quality, safety, cost and latency**, not just correctness.
3. A release compares the candidate with a stored **baseline** and applies a **gate**: no critical-case regression, a bounded drop in pass rate, a bounded increase in cost and latency.
4. The gate runs in CI on every change to prompts, tools, model configuration or policy, and the report is attached to the change.
5. Production telemetry feeds new failure cases back into the suite.
6. The harness lives in [`eval-harness/`](../eval-harness/) and is framework-neutral: it evaluates any agent through a small adapter.

## Alternatives considered

- **Manual spot checks.** Inconsistent, not repeatable, not auditable.
- **Evaluate only on a schedule.** Finds regressions after release.
- **Pass rate only.** Misses cost and latency regressions and safety-critical cases hidden in an average.

## Consequences

- Changes ship with evidence; reviewers see the diff in behaviour, not just in text.
- Maintaining datasets is real work and needs an owner. Small suites give wide uncertainty, so reports show flipped cases and sample sizes, not only percentages.
- LLM-based graders are probabilistic; they are pluggable and calibrated against human-labelled cases, and critical cases prefer deterministic graders.
