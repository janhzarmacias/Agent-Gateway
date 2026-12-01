# ADR 0001: Enforce authorisation at a gateway, not inside each agent

- Status: accepted
- Date: 2026-12-01

## Context

Teams build agents on different frameworks and platforms. Each agent decides at run time which tool to call, based on model output that can be steered by untrusted text (user input, documents, web pages, other agents). We need permissions, approvals, budgets and an audit trail that hold even when an agent misbehaves.

## Decision

All tool calls pass through one gateway that authenticates the agent and makes the allow, approve or deny decision outside the agent process. The gateway, not the agent, holds the credentials for the upstream tools.

## Alternatives considered

- **Instructions in the system prompt** ("never refund more than X"). Not enforceable; a successful injection removes the control together with the agent's judgement.
- **Guardrails inside each agent framework.** Inconsistent across teams and frameworks, and a compromised or buggy agent can skip its own checks.
- **Network controls only.** Good for reachability, blind to which action and which arguments, and gives no approvals or cost attribution.

## Consequences

- One place to enforce, observe, meter and stop agents, independent of framework.
- Adds a network hop and a component that must be highly available and must be the *only* route to the tools.
- Protects *actions*; it does not inspect the content the model reads or writes. That needs a separate safeguard layer.
- Teams integrate by pointing tool calls at the gateway, which is cheap compared with re-implementing controls per framework.
