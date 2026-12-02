# 4. Governed multi-agent orchestration

## Problem

A business process spans several capabilities with different data scopes, owners and risk (for example intake, entitlement check, refund). One agent with every tool would mix security scopes and degrade tool selection. Several uncontrolled agents calling each other would be unauditable.

## When to use it

Only when a reason from [ADR 0006](../adr/0006-single-agent-first.md) applies: different security boundary, different ownership, tool overload or isolation. Otherwise stay with a single agent or a workflow.

## Structure

```mermaid
flowchart TB
    USR["User or event"] --> SUP["Supervisor / orchestrator<br/>plans and routes"]
    subgraph SPEC["Specialist agents (each with its own identity and policy)"]
        S1["Intake agent<br/>L1 read"]
        S2["Entitlement agent<br/>L1 read"]
        S3["Resolution agent<br/>L3 act with approval"]
    end
    SUP -->|"handoff = tool call"| GW["Agent Gateway"]
    S1 --> GW
    S2 --> GW
    S3 --> GW
    GW --> T1["Customer data tools"]
    GW --> T2["Entitlement service"]
    GW --> T3["Payments / case tools"]
    GW --> APPR["Human approval<br/>(dual control for critical)"]
    APPR --> GW
    GW --> AUD[("Audit<br/>agent, on-behalf-of,<br/>tool, decision")]
    SUP -.-> MEM["Shared state<br/>case context only"]
    S1 -.-> MEM
    S2 -.-> MEM
    S3 -.-> MEM
```

## Components

| Component | Responsibility |
|---|---|
| Supervisor | Decomposes the request, routes to specialists, merges results; holds no write tools of its own |
| Specialists | Narrow tool sets and instructions; **separate identity, policy entry, owner and autonomy level** each ([ADR 0008](../adr/0008-agent-identity-and-delegation.md), [ADR 0009](../adr/0009-autonomy-levels.md)) |
| Gateway | Every tool call and every **hand-off** is a mediated call: authenticated, authorised, metered, audited |
| Shared state | Minimal case context passed between agents; sensitive data is scoped to the agent that needs it |
| Approval | Consequential actions wait for a human; critical ones need two approvers |

## Key decisions

- **Hand-offs are actions.** They go through the gateway so the trail shows which agent asked which agent to do what, under which user context.
- **Least privilege per specialist.** The resolution agent can act but cannot read everything; the intake agent can read but cannot act.
- **The supervisor does not accumulate permissions.** It routes; it does not inherit the union of all tools.
- **Bound the loops.** Maximum steps, maximum depth of delegation and a per-case budget, enforced by the gateway.
- **Delegated identity flows through.** The user on whose behalf work is done is carried across hand-offs, and effective rights are the intersection at every hop.

## Non-functional requirements

| Attribute | Requirement |
|---|---|
| Security | Each agent's blast radius is limited to its own policy; a compromised specialist cannot act outside it |
| Latency | End-to-end time is the sum of hand-offs; set a per-case target and parallelise independent specialists |
| Cost | Cost per case tracked across all agents involved; per-case and per-agent budgets |
| Observability | One trace per case with a span per agent and per tool call, joined by a case id |
| Reliability | Define behaviour for a failed or slow specialist: retry, degrade or escalate to a human |
| Evolution | Replace or retire one specialist without redeploying the others ([ADR 0006](../adr/0006-single-agent-first.md)) |

## Failure modes and mitigations

| Failure | Mitigation |
|---|---|
| Infinite delegation or ping-pong | Step and depth limits; loop detection on repeated identical calls |
| Context leaks between agents | Pass only what the next agent needs; scope sensitive fields |
| One agent's error cascades | Validate outputs at each hand-off; fail the case rather than propagate |
| Responsibility is unclear after an incident | Per-agent owner and audit trail with the on-behalf-of user |
| Cost multiplies silently | Per-case budget and cost-per-case metric |

## What not to do

- Do not let agents call each other directly, outside the gateway.
- Do not give the supervisor all tools "for convenience".
- Do not evaluate only each agent in isolation; add end-to-end case scenarios.

## Evaluation focus

Per-agent suites plus end-to-end scenarios: correct routing, correct refusal when a specialist lacks authority, no action without required approval, cost per case, and hand-off failure handling. See [reference architecture 3](03-eval-pipeline-in-ci.md).

## Platform mapping (examples)

Orchestration can be built on an agent framework (for example Microsoft Agent Framework or an equivalent) or on a workflow engine; open protocols such as MCP for tools and A2A for agent-to-agent communication reduce integration cost where needed. The gateway pattern applies regardless of framework.
