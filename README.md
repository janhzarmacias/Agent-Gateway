# Agent Gateway

[![CI](https://github.com/janhzarmacias/agent-gateway/actions/workflows/ci.yml/badge.svg)](https://github.com/janhzarmacias/agent-gateway/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

**A policy-enforcing gateway between AI agents and the tools they can act on.**
Default-deny permissions, risk-based human approval, a kill switch, per-agent cost budgets and a tamper-evident audit trail, enforced *outside* the agent, where a prompt injection cannot talk its way past them.

> Status: reference implementation (v0.1). It is meant to show the architecture and the decisions behind it, with working, tested code. It is not production-hardened; see [Limitations](#limitations-and-roadmap).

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
| **Agent inventory** | Every agent has an accountable owner, a risk class and an explicit tool allow-list, declared in versioned YAML |
| **Least privilege** | Default deny. Unknown tools, tools outside the allow-list and unknown agents are refused |
| **Risk-based human approval** | Policy-flagged and high-risk tools return `202` and wait for a human. Arguments are frozen at request time, so the approver approves exactly what will run |
| **Re-check at execution** | A pending approval is re-evaluated when it is approved, so a suspended agent or an exhausted budget cannot be bypassed by a stale approval |
| **Kill switch and retirement** | Suspend, resume or permanently retire an agent; every change records the actor |
| **Cost control** | Tool cost plus reported model usage is metered per agent per month, with a hard budget and a cost-per-executed-call metric |
| **Tamper-evident audit** | Append-only JSONL with a SHA-256 hash chain; raw arguments are never stored, only digests |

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

Decision order (`src/agent_gateway/engine.py`): agent status, then tool catalogue, then permission, then budget, then approval rules, then tool risk. Details in [docs/architecture.md](docs/architecture.md).

## Quickstart

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest                                   # 33 tests

export AGENT_GATEWAY_ADMIN_TOKEN=change-me
uvicorn --factory agent_gateway.app:app_from_env --port 8080
```

The example policy in [`config/policy.example.yaml`](config/policy.example.yaml) defines two agents. Their demo tokens are `demo-token-support` and `demo-token-billing`; never reuse them.

```bash
SUP=(-H "Authorization: Bearer demo-token-support" -H "X-Agent-Id: support-agent")
ADM=(-H "Authorization: Bearer change-me")
JSON=(-H "content-type: application/json")

# 1. Allowed, low risk: executes immediately
curl -s localhost:8080/v1/tool-calls "${SUP[@]}" "${JSON[@]}" \
  -d '{"tool":"tickets.read","arguments":{"ticket_id":"T-1"}}'

# 2. Outside the allow-list: denied (403)
curl -s localhost:8080/v1/tool-calls "${SUP[@]}" "${JSON[@]}" \
  -d '{"tool":"payments.refund","arguments":{"order_id":"O-1","amount":40}}'

# 3. Requires approval: returns 202 and an approval_id
curl -s localhost:8080/v1/tool-calls "${SUP[@]}" "${JSON[@]}" \
  -d '{"tool":"tickets.close","arguments":{"ticket_id":"T-9"}}'

# 4. A human approves; the frozen arguments run now
curl -s localhost:8080/v1/approvals/<approval_id>/decision "${ADM[@]}" "${JSON[@]}" \
  -d '{"approve":true,"approver":"ana@example.com"}'

# 5. Operate: usage, kill switch, audit verification
curl -s localhost:8080/v1/agents/support-agent/usage "${ADM[@]}"
curl -s -X POST localhost:8080/v1/agents/support-agent/suspend "${ADM[@]}" "${JSON[@]}" \
  -d '{"actor":"secops@example.com","note":"anomaly"}'
curl -s localhost:8080/v1/audit/verify "${ADM[@]}"
```

## Design decisions

The reasoning is written down as ADRs:

1. [Enforce at a gateway, not inside each agent](docs/adr/0001-enforce-at-a-gateway.md)
2. [Risk-based human approval with frozen arguments](docs/adr/0002-risk-based-approval-with-frozen-arguments.md)
3. [Hash-chained audit log that stores digests, not payloads](docs/adr/0003-hash-chained-audit-log.md)
4. [Declarative YAML policy now, pluggable engine later](docs/adr/0004-declarative-policy-first.md)

## Architect deliverables

Beyond the code, the repository carries the artefacts an architect owns:

| Deliverable | Document |
|---|---|
| Problem, stakeholders, build / buy / extend, ROI and TCO | [docs/business-case.md](docs/business-case.md) |
| Use cases, functional requirements, quality attribute scenarios | [docs/requirements.md](docs/requirements.md) |
| Context, components, request lifecycle, decision order | [docs/architecture.md](docs/architecture.md) |
| Decisions and trade-offs | [ADRs](docs/adr/) |
| Threats and mitigations | [docs/threat-model.md](docs/threat-model.md) |
| Target deployment, container image | [docs/deployment.md](docs/deployment.md), [`Dockerfile`](Dockerfile) |
| SLOs, alerts, runbooks, change management | [docs/operations.md](docs/operations.md) |
| Phased roadmap, RACI, success metrics, risk register | [docs/adoption-roadmap-and-risks.md](docs/adoption-roadmap-and-risks.md) |
| Mapping to Microsoft's AI agent governance guidance | [docs/caf-alignment.md](docs/caf-alignment.md) |

## Project layout

```
src/agent_gateway/
  config.py      agent inventory, tool catalogue, price table (validated)
  engine.py      pure, default-deny decision function
  approvals.py   approval queue with TTL and frozen arguments
  metering.py    per-agent cost and budget accounting
  audit.py       hash-chained append-only audit log
  tools.py       demo tool backends (swap for MCP servers / APIs)
  app.py         FastAPI surface
docs/            business case, requirements, architecture, ADRs, threat model,
                 deployment, operations, roadmap and risks, governance mapping
tests/           policy, audit chain and end-to-end API behaviour
```

## Limitations and roadmap

Honest scope for v0.1:

- State (pending approvals, spend counters) is in memory and resets on restart. Next: a persistent store.
- Agents authenticate with static bearer tokens and the admin API uses one shared token with an asserted approver name. Next: short-lived workload identity and OIDC-backed approvers.
- Model usage is self-reported by the agent, so it is a trust boundary. Next: route model calls through the gateway too.
- It enforces *what an agent may do*, not *what content it reads*. Prompt-injection content defences are a separate layer.
- Policy is per tool, not per argument. Next: argument-level constraints (for example a refund ceiling) via a pluggable engine.
- Planned: OpenTelemetry traces, MCP-native proxying, external anchoring of the audit head hash, and an agent eval harness that gates changes in CI.

## License

MIT. See [LICENSE](LICENSE).
