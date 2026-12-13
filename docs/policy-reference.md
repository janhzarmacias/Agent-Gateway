# Policy reference

The policy is a YAML file loaded at startup (`AGENT_GATEWAY_CONFIG`). Invalid or inconsistent policy refuses to start. See `config/policy.example.yaml`.

## Top level

| Field | Meaning |
|---|---|
| `approval_ttl_seconds` | How long a pending approval stays valid |
| `tools` | Tool catalogue; anything missing is denied as `unknown_tool` |
| `models` | Price table (USD per 1K input/output tokens) for metering |
| `agents` | Agent inventory |

## Tool

| Field | Meaning |
|---|---|
| `risk` | `low`, `medium`, `high`; `high` always needs a human |
| `cost_usd` | Fixed cost counted per executed call |
| `approvals_required` | 1–5 distinct verified approvers |
| `requires_delegation` | The call must carry `on_behalf_of` |

## Agent

| Field | Meaning |
|---|---|
| `owner` | Accountable team or person |
| `risk` | Risk class of the agent |
| `autonomy` | `L0`–`L4` (ADR 0009). Validated: L0 has no tools; `approval_required` or high-risk tools need L3 or above |
| `token_sha256` | SHA-256 digest, or a list of digests for rotation |
| `allowed_tools` | Default-deny allow-list |
| `approval_required` | Tools needing a human for this agent |
| `rules` | Argument rules (below) |
| `monthly_budget_usd` | Calendar-month cap; calls are denied once reached |
| `rate_limit_per_minute` | Token bucket per agent, per instance; `429` with `Retry-After` |
| `status` | Initial lifecycle status; the database wins afterwards |

## Argument rules

```yaml
- name: refund-over-100-dual-control
  tool: payments.refund
  when: { arg: amount, gt: 100 }     # exactly one of gt gte lt lte eq ne in matches
  then: approval                     # or deny
  approvals: 2
```

Numeric operators **fail closed**: a missing, non-numeric or boolean value matches, so omitting `amount` cannot dodge a limit.

## Decision order

status → unknown tool → not permitted → delegation → budget → deny rules → approval (policy, high risk, rule) → allow. The first match wins, and `deny` rules beat `approval` rules.

## Delegated identity and idempotency (adr/0015)

| Field | Where | Meaning |
|---|---|---|
| `tools.<name>.required_scope` | tool | scope a delegated token needs |
| `agents.<id>.delegation_actor` | agent | last `act.sub` the token must carry |
| `agents.<id>.require_delegated_token` | agent | refuse the static token on tool calls |

Enable with `AGENT_GATEWAY_DELEGATION_ISSUER` and `AGENT_GATEWAY_DELEGATION_PUBLIC_KEY_FILE` (RS256, audience `agent-gateway`). A tool call whose arguments include `operation_key` is executed at most once per agent; a repeat returns the stored response with `Idempotent-Replay: true`.
