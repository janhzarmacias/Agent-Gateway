# Threat model

Scope: the gateway between AI agents and their tools. The agent runtime, the model provider and the tool backends are out of scope except where they touch the gateway's guarantees.

Assumption: **the agent can be manipulated**. Prompt injection, poisoned documents or a bug can make it attempt actions its owner never intended. The gateway must stay safe when that happens.

## Assets

- Actions that change the real world (refunds, closures, writes)
- Credentials for upstream tools
- The audit trail
- The monthly spend budget

## Threats and mitigations

| # | Threat | Mitigation in v0.1 | Residual risk / next step |
|---|---|---|---|
| 1 | Prompt injection pushes an agent to call a tool it should not | Per-agent allow-list, default deny, unknown tools refused | An injected call to a tool the agent *is* allowed to use still succeeds. Mitigate with approvals on consequential tools and argument-level limits (roadmap) |
| 2 | Agent triggers a high-impact action silently | High-risk tools and policy-flagged tools always require a human | Approval fatigue if too many tools are flagged; keep the list small and risk-based |
| 3 | Approval is obtained for one request, a different one runs | Tool and arguments frozen at request time; the approver's decision applies to those exact bytes | None known in scope |
| 4 | Stale approval used after circumstances changed | TTL (default 15 min); policy re-evaluated at approval time, so suspension, retirement or an exhausted budget revoke it | Exposure window equals the TTL |
| 5 | Agent approves its own request | Approvals need the admin credential, which agents do not hold (tested) | Single shared admin token; approver name is asserted, not proven. Next: OIDC identity per approver |
| 6 | Agent token stolen | Only SHA-256 digests stored; constant-time comparison; instant suspend and permanent retire | Static long-lived tokens. Next: short-lived workload identity |
| 7 | Agent calls the tool directly, bypassing the gateway | Out of the gateway's control | Requires network policy so the gateway is the only path (see architecture) |
| 8 | Audit log altered to hide an action | SHA-256 hash chain; `verify` detects edits, deletions and reordering (tested) | An attacker who can rewrite the whole file can recompute the chain. Anchor the head hash externally or ship to write-once storage |
| 9 | Sensitive data leaks through logs | Only a digest of arguments is stored | Digests allow confirming a suspected payload but not reading one; accepted trade-off |
| 10 | Runaway loop or cost abuse | Monthly hard budget per agent; kill switch; per-call cost metered | Model usage is self-reported, so an agent can under-report. Route model calls through the gateway (roadmap) |
| 11 | Probing for which tools or budgets exist | Permission is checked before budget; unauthorised callers get a generic reason | Reason codes are intentionally explicit for legitimate agents |
| 12 | Gateway restart loses state | Documented | Pending approvals and spend reset. Next: persistent store |

## What this gateway does not protect against

- Malicious or compromised tool backends
- Harmful *content* the model reads or writes (that needs input and output safeguards, a different layer)
- A compromised admin credential with full operator rights
