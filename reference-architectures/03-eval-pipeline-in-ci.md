# 3. Evaluation pipeline in CI

## Problem

Agent behaviour changes with the model, prompt, tools, retrieval data and policy. Without measurement, regressions are discovered by users. Reviewers cannot judge a prompt change by reading the diff.

## When to use it

For every agent that takes actions or answers users. The depth scales with risk ([ADR 0012](../adr/0012-evaluation-gated-releases.md)).

## Structure

```mermaid
flowchart TB
    CH["Change<br/>prompt, model, tools,<br/>policy, retrieval config"] --> PR["Pull request"]
    PR --> CI["CI job"]
    subgraph CI_["Evaluation job"]
        direction TB
        DS[("Datasets<br/>functional, adversarial,<br/>critical cases")] --> RUN["Runner<br/>executes agent<br/>per case"]
        RUN --> GR["Graders<br/>deterministic first,<br/>LLM judge where needed"]
        GR --> MET["Metrics<br/>quality, safety,<br/>cost, latency"]
        MET --> CMP["Compare with<br/>baseline"]
        CMP --> GATE{"Gate"}
    end
    CI --> CI_
    GATE -->|pass| REP["Report on the PR"]
    GATE -->|fail| BLOCK["Block merge<br/>with flipped cases"]
    REP --> MERGE["Merge and release"]
    MERGE --> PROD["Production"]
    PROD --> TEL["Telemetry and<br/>user feedback"]
    TEL -->|"new failure cases"| DS
    MERGE -->|"update baseline"| BASE[("Baseline results")]
    BASE --> CMP
```

## Components

| Component | Responsibility |
|---|---|
| Datasets | Cases with inputs, expected outcomes and tags; include **critical** cases that must never regress and **adversarial** cases (injection, policy violations) |
| Runner | Calls the agent through an adapter and records output, tool calls, tokens and latency |
| Graders | Deterministic checks first (exact, contains, regex, expected and forbidden tool calls); a pluggable LLM judge for open-ended answers, calibrated against human labels |
| Metrics | Pass rate, per-tag breakdown, safety violations, cost, latency percentiles |
| Gate | Thresholds against the baseline: zero critical regressions, a bounded pass-rate drop, bounded cost and latency growth |
| Report | Markdown for the pull request and JSON for history; lists **flipped cases** so reviewers see what changed |
| Feedback loop | Production failures become new cases |

This repository provides the runner, graders, metrics, gate and report in [`eval-harness/`](../eval-harness/).

## Key decisions

- **Gate on more than accuracy.** A release that is correct but twice as expensive or twice as slow is a regression.
- **Critical cases are binary.** One failure blocks, whatever the average says.
- **Deterministic graders for anything safety-relevant.** Judges are probabilistic.
- **Small suites report uncertainty.** Show sample size and flipped cases; do not over-read a one-point change on 30 cases.

## Non-functional requirements

| Attribute | Requirement |
|---|---|
| Runtime | PR gate completes in minutes; heavier suites run nightly |
| Cost | Cap model spend per evaluation run; reuse recorded responses where the change does not touch the model |
| Reproducibility | Pin model versions and seeds where supported; store the configuration with each result |
| Security | Evaluation data may contain sensitive material; handle and retain it like production data |
| Evolution | Datasets are versioned; a changed dataset resets or re-computes the baseline explicitly |

## Failure modes and mitigations

| Failure | Mitigation |
|---|---|
| Flaky results from non-determinism | Repeat runs and gate on aggregates; mark known flaky cases |
| Judge drift | Pin judge model, calibrate on labelled cases, spot-check |
| Dataset overfitting | Hold-out set not used when tuning prompts |
| Baseline rot | Update on every accepted release, with the report stored |
| Gate ignored | Make it a required check, and review overrides |

## What not to do

- Do not evaluate once at launch and never again.
- Do not use an LLM judge as the only check for safety rules.
- Do not tune prompts against the same cases you gate on without a hold-out.

## Platform mapping (examples)

Any CI system (the included example uses GitHub Actions). Hosted evaluation services can supply datasets, judges and dashboards; the gate logic stays in your pipeline.
