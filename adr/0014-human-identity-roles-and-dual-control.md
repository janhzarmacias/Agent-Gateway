# ADR 0014: Verified human identity, roles and dual control

- Status: accepted
- Date: 2026-12-01

## Context

A shared admin token plus an "approver" string in the request body proves nothing: anyone with the token can claim to be anyone, and no one can be held to a decision. For high-impact actions regulators and auditors expect named, authenticated approvers and, for the most critical, two of them.

## Decision

- Humans authenticate with OIDC-issued JWTs verified in the gateway (`auth.py`): signature, issuer, audience and expiry are checked; **only asymmetric algorithms** are accepted (blocks `none` and HS256 key-confusion); keys come from a PEM or a JWKS selected by `kid`.
- Roles come from a claim: `approver`, `operator`, `auditor`, `admin`. Endpoints require specific roles; denial is audited.
- The approver identity written to the audit log is the verified `sub`, never a body field.
- `approvals_required` can be set per tool or by an argument rule (for example refunds over 100 need 2). Votes must come from **distinct verified** identities; a rejection ends the request.
- Segregation of duties: an approver cannot approve an action taken on their own behalf (`on_behalf_of`).
- The legacy shared token remains for bootstrap and demos as an **unverified** principal: it cannot satisfy dual control.
- Policy is re-evaluated at every vote, so suspension or budget exhaustion between votes stops the action.

## Alternatives considered

- **Gateway-managed users and passwords.** More code to secure; duplicates the company IdP.
- **mTLS for humans.** Strong, but heavy for approvers using a browser or chat tool.
- **Trusting a header set by a proxy.** Simple, but moves the trust boundary somewhere this repo cannot test.

## Consequences

- Approver actions are attributable and testable.
- The gateway depends on the IdP's key distribution; this repo reads keys from files and does not fetch or refresh JWKS remotely.
- Token revocation relies on short token lifetimes, since the gateway does no introspection.
