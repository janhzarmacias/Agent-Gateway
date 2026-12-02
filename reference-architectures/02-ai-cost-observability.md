# 2. AI cost observability across providers

## Problem

Several teams call several model providers and tools. Spend arrives as one provider invoice per month with no attribution to the team, application, agent or use case that caused it. Nobody can answer "what does a successful task cost?" or stop a runaway loop before the bill does.

## When to use it

Whenever more than one team or provider is involved, or agent loops can multiply calls. Skip it only for a single small application with a fixed budget.

## Structure

```mermaid
flowchart LR
    subgraph APPS["Applications and agents"]
        A1["App / agent A"]
        A2["App / agent B"]
    end
    A1 --> PX["AI gateway / proxy<br/>identity, tags, routing"]
    A2 --> PX
    PX --> P1["Provider 1"]
    PX --> P2["Provider 2"]
    PX --> P3["Self-hosted model"]
    PX -->|"usage event<br/>agent, team, use case,<br/>model, tokens, latency"| BUS["Event stream"]
    BUS --> ENR["Enrichment<br/>price table, ownership,<br/>outcome labels"]
    ENR --> STORE[("Cost store<br/>time series + facts")]
    STORE --> DASH["Dashboards<br/>by team, agent, model"]
    STORE --> BUD["Budget service<br/>thresholds"]
    BUD -->|"warn / throttle / block"| PX
    P1 -.->|"invoice / usage export"| REC["Reconciliation"]
    P2 -.-> REC
    REC --> STORE
```

## Components

| Component | Responsibility |
|---|---|
| Gateway / proxy | Single entry for model and tool calls; authenticates the caller, attaches attribution tags (team, agent, use case), applies routing and fallback ([ADR 0011](../adr/0011-model-selection-and-routing.md)) |
| Usage event | One record per call: caller, tags, provider, model version, input and output tokens, latency, status, request id |
| Enrichment | Joins a **versioned price table** and ownership data to compute cost; attaches outcome labels when known (task succeeded or failed) |
| Cost store | Queryable facts and time series |
| Budget service | Per-agent and per-team thresholds with actions: notify, throttle, block |
| Reconciliation | Compares computed cost with provider invoices or usage exports and reports drift |

## Key decisions

- **Meter at a choke point you control**, not by trusting callers to report usage. Self-reported usage can under-state (a known limit of this repository's gateway, see its [threat model](../docs/threat-model.md)).
- **Attribute by agent identity** ([ADR 0008](../adr/0008-agent-identity-and-delegation.md)), not by API key shared between teams.
- **Track unit economics, not only totals.** Cost per successful task and per outcome tell you whether an agent is worth running; total spend alone does not.
- **Version the price table.** Prices and models change; historical cost must be reproducible.
- **Budgets act, not just report.** Soft thresholds notify; hard thresholds stop spend.

## Non-functional requirements

| Attribute | Requirement |
|---|---|
| Accuracy | Computed cost within an agreed tolerance of the invoice (for example 2 to 3 percent), measured by reconciliation |
| Latency | Metering is off the critical path (asynchronous event) except the budget check, which is a fast local decision |
| Availability | Metering outage must not silently disable budgets; define fail-open or fail-closed per risk class and document it |
| Privacy | Usage events carry metadata, not prompts or completions, unless an approved debugging mode is on |
| Observability | The cost pipeline is itself monitored: event lag, drop rate, reconciliation drift |
| Evolution | Adding a provider means a price entry and an adapter, not a new reporting stack |

## Failure modes and mitigations

| Failure | Mitigation |
|---|---|
| Untagged traffic | Reject calls without identity at the proxy; report "unattributed" spend as an alert |
| Price table out of date | Reconciliation drift alert; owner and review cadence for the table |
| Event loss | Durable stream, idempotent writes, periodic recount from provider exports |
| Retry storms inflate cost | Per-agent rate limits and loop detection (repeated identical calls) |
| Free-tier and caching effects distort unit cost | Record cache hits and discounts as separate fields |

## What not to do

- Do not rely on monthly provider invoices as your only source of truth.
- Do not store raw prompts in the cost store by default.
- Do not set budgets without an owner who is told when they are reached.

## Evaluation and verification

Replay a recorded traffic sample through the pipeline and compare the result with a known cost. Test the budget path with a synthetic runaway agent. See [reference architecture 3](03-eval-pipeline-in-ci.md) for how to gate changes.

## Platform mapping (examples)

An API management layer or a purpose-built AI proxy can act as the gateway; events go to a stream and warehouse of your choice; dashboards in your BI tool. The pattern does not depend on a vendor.
