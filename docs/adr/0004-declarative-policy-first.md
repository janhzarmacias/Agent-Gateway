# ADR 0004: Declarative YAML policy now, pluggable engine later

- Status: accepted
- Date: 2026-12-01

## Context

The gateway needs a policy model that owners and reviewers can read. A general policy language is powerful but heavy, and the first version should prove the control, not the language.

## Decision

Describe the agent inventory, tool catalogue and prices in a validated YAML file, and keep the decision itself in one pure function, `engine.evaluate(agent, status, tool, tool_cfg, spent_usd) -> Decision`.

The file is plain data, reviewed in pull requests, and validated at start-up (for example, an agent that references an unknown tool fails fast).

## Alternatives considered

- **Open Policy Agent (Rego) or Cedar from day one.** Expressive and standard, but adds a runtime and a language to learn before the basic controls are proven.
- **Policy as code scattered across handlers.** Hard to review and impossible to test in isolation.

## Consequences

- Rules are easy to read, diff and unit test; the decision order is explicit and documented.
- Expressiveness is limited: policy is per tool, not per argument (no "refunds up to 100"). That is the first thing to add.
- Because `evaluate` is a single seam, swapping in OPA or Cedar later changes one function, not the API.
