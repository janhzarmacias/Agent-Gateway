# Architecture

## Goal

Give an organisation one place where it can answer, for every AI agent and every tool call: *who is acting, are they allowed, did a human need to approve it, what did it cost, and can we prove it later?*

## Principles

1. **Enforce outside the agent.** The agent is treated as untrusted input, because a prompt injection can change what it tries to do. See [ADR 0001](../adr/0001-enforce-at-a-gateway.md).
2. **Default deny.** Capability is granted explicitly, per agent, per tool.
3. **Scale control with risk.** Routine low-risk actions flow; consequential actions need a human. Approvals that do not reduce risk are friction.
4. **Make every decision attributable.** Each outcome is recorded with the agent, tool, reason and a digest of the arguments.
5. **Keep the policy decision pure.** `engine.evaluate` has no I/O, so every rule is a one-line test.

## System context

Who and what the gateway talks to. Dashed elements are planned integrations, not implemented.

```mermaid
flowchart TB
    OWN["Agent owner<br/>(engineering team)"]
    APR["Human approver"]
    SEC["Security and audit"]
    AG["AI agents<br/>(any framework)"]
    GW["Agent Gateway<br/>(this system)"]
    TL["Tool backends<br/>MCP servers, internal APIs"]
    IDP["Identity provider<br/>OIDC / SSO"]
    TEL["Telemetry and SIEM"]
    OWN -->|"policy pull requests"| GW
    AG -->|"tool calls"| GW
    GW -->|"approved calls"| TL
    APR -->|"approve or reject"| GW
    SEC -->|"suspend, usage, verify"| GW
    GW -.->|"approver and agent identity"| IDP
    GW -.->|"metrics, traces, audit stream"| TEL
    style IDP stroke-dasharray: 5 5
    style TEL stroke-dasharray: 5 5
```

The container-level view (authentication, policy engine, approval queue, executor, cost meter, audit log) is the diagram in the [README](../README.md#architecture). The deployment view is in [deployment](deployment.md).

## Components

| Component | Responsibility |
|---|---|
| Authentication | Verifies the agent token (SHA-256 digest, constant-time compare) and binds the call to an agent id |
| Policy engine | Pure function: status, catalogue, permission, budget, approval rules, risk |
| Approval queue | Freezes the tool name and arguments, applies a TTL, supports approve or reject, re-checks policy at execution time |
| Tool executor | Validates arguments and runs the upstream tool (demo backends here; MCP servers or APIs in practice) |
| Cost meter | Adds tool cost and reported model usage per agent per month; enforces the budget |
| Audit log | Hash-chained, append-only JSONL; stores argument digests, not payloads |
| Lifecycle API | Suspend, resume, retire; usage report; audit verification |

## Request lifecycle

```mermaid
sequenceDiagram
    participant Ag as Agent
    participant GW as Gateway
    participant H as Human approver
    participant T as Tool backend

    Ag->>GW: POST /v1/tool-calls (payments.refund, args)
    GW->>GW: authenticate agent, evaluate policy
    GW->>GW: audit approval.requested (argument digest)
    GW-->>Ag: 202 approval_required (approval_id)
    H->>GW: POST /v1/approvals/:id/decision (approve)
    GW->>GW: re-evaluate (status, budget)
    GW->>T: execute the frozen arguments
    T-->>GW: result
    GW->>GW: audit tool_call.executed and approval.approved
    Ag->>GW: GET /v1/approvals/:id
    GW-->>Ag: approved, with result
```

A call that policy allows executes in the same request (`200`). A call that policy denies returns `403` with a machine-readable reason (`tool_not_permitted`, `unknown_tool`, `budget_exceeded`, `agent_suspended`, `agent_retired`).

## Decision order

```mermaid
flowchart TD
    S{"Agent active?"} -- no --> D1["deny: agent_suspended / agent_retired"]
    S -- yes --> C{"Tool in catalogue?"}
    C -- no --> D2["deny: unknown_tool"]
    C -- yes --> P{"Tool in agent allow-list<br/>or approval list?"}
    P -- no --> D3["deny: tool_not_permitted"]
    P -- yes --> B{"Budget left?"}
    B -- no --> D4["deny: budget_exceeded"]
    B -- yes --> R{"Approval required by policy?"}
    R -- yes --> A1["approval_required_by_policy"]
    R -- no --> K{"Tool risk is high?"}
    K -- yes --> A2["approval: high_risk_tool"]
    K -- no --> OK["allow"]
```

Permission is checked before budget on purpose: an unauthorised caller learns nothing about an agent's spend.

## Trust boundaries

- **Agent to gateway**: untrusted. Authenticated, never believed.
- **Gateway to tools**: trusted network path; the gateway holds the tool credentials, the agent does not.
- **Approver to gateway**: privileged. Uses a separate admin credential, so an agent cannot approve its own request (covered by tests).
- **Audit file**: tamper-evident, not tamper-proof. See [ADR 0003](../adr/0003-hash-chained-audit-log.md).

## Deployment notes

For this to be a real control, the network must make the gateway the *only* path from agents to tools. Otherwise an agent can simply call the tool directly. In practice that means network policy or private endpoints for the tool backends, with credentials held by the gateway and never by the agent. Run more than one replica behind a load balancer only after approvals and spend move to a shared store (see roadmap in the README).
