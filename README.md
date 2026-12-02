# Agent Gateway

[![CI](https://github.com/janhzarmacias/agent-gateway/actions/workflows/ci.yml/badge.svg)](https://github.com/janhzarmacias/agent-gateway/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

**A policy-enforcing gateway between AI agents and the tools they can act on.**
Default-deny permissions, risk-based human approval, a kill switch, per-agent cost budgets and a tamper-evident audit trail, enforced *outside* the agent, where a prompt injection cannot talk its way past them.

> Status: v0.2. Working, tested code with durable state, verified human identity and dual control, built together with the architecture documents behind it. It has not been run in production or load-tested; see [Limitations](#limitations-and-roadmap).

## Why this exists

Most agent demos stop at "the model can call a tool". Production raises harder questions:

- What is this agent *allowed* to do, and who is accountable for it?
- Which actions need a human, and what exactly did that human approve?
- How do we stop one agent in seconds when it misbehaves?
- Who is spending the budget, and what does a successful task actually cost?
- Can we prove afterwards what happened?

Prompts are not a security boundary. Agent Gateway moves those answers into one small, auditable control point that every tool call must pass through.

## What it does

| Capability | How it works |
|---|---|
| **Agent inventory** | Every agent has an accountable owner, risk class, autonomy level (L0 to L4) and explicit tool allow-list in versioned YAML, validated at startup |
| **Least privilege** | Default deny. Unknown tools, tools outside the allow-list and unknown agents are refused |
| **Argument-level rules** | For example credits up to 25 run automatically, up to 100 need approval, above 100 are denied. Numeric rules fail closed on missing or mistyped values |
| **Risk-based human approval** | High-risk and policy-flagged calls return `202` and wait for a human. Arguments are frozen, so the approver approves exactly what will run |
| **Verified approvers and roles** | OIDC JWTs (asymmetric algorithms only) with `approver`, `operator`, `auditor`, `admin` roles; the audit log records the proven identity |
| **Dual control** | A rule or tool can require N distinct verified approvers; one rejection ends the request |
| **Delegation** | Calls can carry `on_behalf_of`; some tools require it, and an approver cannot approve an action taken on their own behalf |
| **Re-check at execution** | Policy is re-evaluated at every vote, so suspension or an exhausted budget cannot be bypassed by a stale approval |
| **Kill switch and retirement** | Suspend, resume or permanently retire an agent; changes are durable and record the actor |
| **Cost and rate control** | Per-agent monthly budget, cost per executed call, and a per-agent rate limit (`429` with `Retry-After`) |
| **Durable state** | Approvals, votes, spend, counters and agent status are stored in SQLite and survive restarts |
| **Tamper-evident audit** | Append-only JSONL hash chain; only digests of arguments are stored; `/v1/audit/head` for external anchoring |
| **Observability** | Prometheus metrics at `/metrics` |

## Architecture

```mermaid
flowchart LR
    A["AI agent (untrusted)"] -->|"tool call + agent token"| AUTH
    subgraph GW["Agent Gateway"]
        direction TB
        AUTH["Authenticate agent"] --> POL["Policy engine<br/>default deny"]
        POL -->|allow| EXE["Execute tool"]
        POL -->|approval required| APP["Approval queue"]
        POL -->|deny| AUD
        EXE --> AUD[("Hash-chained<br/>audit log")]
        EXE --> MET["Cost meter<br/>and budgets"]
    end
    H["Human approver"] -->|decision| APP
    APP -->|approved| EXE
    EXE --> T["Upstream tools<br/>(MCP servers, APIs)"]
    OPS["Owner / SecOps"] -->|"suspend, retire,<br/>usage, verify"| GW
```

Decision order (`src/agent_gateway/engine.py`): status, tool catalogue, permission, delegation, budget, argument deny rules, then approval (policy, tool risk, argument rules). Details in [docs/architecture.md](docs/architecture.md) and [docs/policy-reference.md](docs/policy-reference.md).

## Quickstart

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest

export AGENT_GATEWAY_ADMIN_TOKEN=change-me   # demo only: an unverified bootstrap principal
uvicorn --factory agent_gateway.app:app_from_env --port 8080
```

The example policy in [`config/policy.example.yaml`](config/policy.example.yaml) defines three agents with demo tokens `demo-token-support`, `demo-token-billing` and `demo-token-triage`; never reuse them. For real approvers configure OIDC (see [docs/operations.md](docs/operations.md)); the shared token cannot satisfy dual control.

```bash
SUP=(-H "Authorization: Bearer demo-token-support" -H "X-Agent-Id: support-agent")
ADM=(-H "Authorization: Bearer change-me")
JSON=(-H "content-type: application/json")

# 1. Allowed, low risk: executes immediately
curl -s localhost:8080/v1/tool-calls "${SUP[@]}" "${JSON[@]}" \
  -d '{"tool":"tickets.read","arguments":{"ticket_id":"T-1"}}'

# 2. Argument rule: a 50 credit needs approval, a 150 credit is denied
curl -s localhost:8080/v1/tool-calls "${SUP[@]}" "${JSON[@]}" \
  -d '{"tool":"credits.issue","arguments":{"account_id":"A-1","amount":50}}'
curl -s localhost:8080/v1/tool-calls "${SUP[@]}" "${JSON[@]}" \
  -d '{"tool":"credits.issue","arguments":{"account_id":"A-1","amount":150}}'

# 3. Outside the allow-list: denied (403)
curl -s localhost:8080/v1/tool-calls "${SUP[@]}" "${JSON[@]}" \
  -d '{"tool":"payments.refund","arguments":{"order_id":"O-1","amount":40}}'

# 4. A human approves the pending request; the frozen arguments run now
curl -s localhost:8080/v1/approvals/<approval_id>/decision "${ADM[@]}" "${JSON[@]}" \
  -d '{"approve":true,"approver":"ana@example.com"}'

# 5. Operate: usage, kill switch, audit verification, metrics
curl -s localhost:8080/v1/agents/support-agent/usage "${ADM[@]}"
curl -s -X POST localhost:8080/v1/agents/support-agent/suspend "${ADM[@]}" "${JSON[@]}" \
  -d '{"actor":"secops@example.com","note":"anomaly"}'
curl -s localhost:8080/v1/audit/verify "${ADM[@]}"
curl -s localhost:8080/metrics "${ADM[@]}"
```

## Design decisions

The reasoning is written down as ADRs:

1. [Enforce at a gateway, not inside each agent](adr/0001-enforce-at-a-gateway.md)
2. [Risk-based human approval with frozen arguments](adr/0002-risk-based-approval-with-frozen-arguments.md)
3. [Hash-chained audit log that stores digests, not payloads](adr/0003-hash-chained-audit-log.md)
4. [Declarative YAML policy now, pluggable engine later](adr/0004-declarative-policy-first.md)
5. [Workflow by default, agent when needed](adr/0005-workflow-by-default-agent-when-needed.md)
6. [Single agent first](adr/0006-single-agent-first.md)
7. [Layered guardrails](adr/0007-layered-guardrails.md)
8. [Agent identity and delegation](adr/0008-agent-identity-and-delegation.md)
9. [Autonomy levels earned with evidence](adr/0009-autonomy-levels.md)
10. [When not to use AI](adr/0010-when-not-to-use-ai.md)
11. [Model selection and routing](adr/0011-model-selection-and-routing.md)
12. [Evaluation-gated releases](adr/0012-evaluation-gated-releases.md)
13. [Durable state in SQLite, Postgres for replicas](adr/0013-durable-state-sqlite-then-postgres.md)
14. [Verified human identity, roles and dual control](adr/0014-human-identity-roles-and-dual-control.md)

## Architect deliverables

Beyond the code, the repository carries the artefacts an architect owns:

| Deliverable | Document |
|---|---|
| Problem, stakeholders, build / buy / extend, ROI and TCO | [docs/business-case.md](docs/business-case.md) |
| Use cases, functional requirements, quality attribute scenarios | [docs/requirements.md](docs/requirements.md) |
| Context, components, request lifecycle, decision order | [docs/architecture.md](docs/architecture.md) |
| Decisions and trade-offs | [ADRs](adr/) |
| Threats and mitigations | [docs/threat-model.md](docs/threat-model.md) |
| Target deployment, container image | [docs/deployment.md](docs/deployment.md), [`Dockerfile`](Dockerfile) |
| SLOs, alerts, runbooks, change management | [docs/operations.md](docs/operations.md) |
| Phased roadmap, RACI, success metrics, risk register | [docs/adoption-roadmap-and-risks.md](docs/adoption-roadmap-and-risks.md) |
| Policy field reference | [docs/policy-reference.md](docs/policy-reference.md) |
| Reference architectures (RAG agent, cost observability, eval in CI, governed multi-agent) | [reference-architectures/](reference-architectures/) |
| Evaluation harness with regression gate (also gates this gateway's policy) | [eval-harness/](eval-harness/) |
| Mapping to Microsoft's AI agent governance guidance | [docs/caf-alignment.md](docs/caf-alignment.md) |

## Project layout

```
src/agent_gateway/
  config.py      inventory, tools, rules, autonomy; validated at startup
  engine.py      pure, default-deny decision function
  auth.py        OIDC/JWT verification and roles
  approvals.py   approval queue: TTL, frozen arguments, votes
  db.py          SQLite state (swap point for Postgres)
  metering.py    cost and budget accounting
  ratelimit.py   per-agent token bucket
  audit.py       hash-chained append-only log
  tools.py       demo tool backends (swap for MCP servers / APIs)
  app.py         FastAPI surface
adr/                    14 architecture decision records
reference-architectures/ four patterns with NFRs and failure modes
eval-harness/           evaluation harness, suites, baselines and release gate
docs/                   business case, requirements, architecture, threat model,
                        deployment, operations, roadmap, policy reference
tests/                  policy, auth, dual control, persistence, audit, API
```

## Performance

Measured, not promised. Read-only tool calls (`tickets.read`) against a single instance, SQLite state with `synchronous=FULL` and an `fsync` per audit record, 2-core Linux VM with the load generator on the same machine:

| Concurrent clients | Requests/s | p50 | p95 |
|---|---|---|---|
| 1 | ~130 to 145 | ~7 ms | ~9 ms |
| 8 | ~195 to 235 | ~32 to 37 ms | ~56 to 66 ms |
| 32 | ~175 to 290 | ~100 to 160 ms | ~190 to 350 ms |

Ranges are the spread over several runs; the numbers are noisy on a shared VM. A commit-per-call reduction (spend and counter in one transaction) gave a modest gain at high concurrency and none for a single client, so the limit is the durable write path, by design: nothing is acknowledged before it is on disk. An agent step waits seconds for a model, so this is ample for fleets of tens to hundreds of agents; it is not a high-traffic API gateway. Beyond it, the next steps are write batching or Postgres ([ADR 0013](adr/0013-durable-state-sqlite-then-postgres.md)). Approval-heavy traffic and other hardware were not measured.

## Limitations and roadmap

What this does not do yet:

- **Single node.** SQLite state means one replica per database. Postgres and shared rate limits are the next step ([ADR 0013](adr/0013-durable-state-sqlite-then-postgres.md)). Rate limiting is per instance.
- **Agent identity is a static bearer token** (digests stored, rotation supported). Short-lived workload identity is not implemented.
- **Human identity relies on your IdP.** Keys are read from files; there is no remote JWKS refresh and no token introspection, so revocation depends on short token lifetimes.
- **Model usage is self-reported** by the agent, so it is a trust boundary. Routing model calls through the gateway is not implemented.
- It enforces *what an agent may do*, not *what content it reads*. Prompt-injection content defences are a separate layer.
- Policy is declarative YAML; a pluggable engine (for example OPA) is not implemented.
- The audit file is tamper-evident, not tamper-proof: anchor the head hash externally.
- Load-tested only at the scale shown under Performance; never run in production. The Docker image and the Mermaid diagrams were not built or rendered locally; CI builds the image.
- Planned: OpenTelemetry traces, MCP-native proxying.

## License

MIT. See [LICENSE](LICENSE).
