# ADR 0008: Every agent has its own identity; delegated actions are bounded by the user's rights

- Status: accepted
- Date: 2026-12-01

## Context

Agents commonly run with a shared service account or a copy of a user's credentials. That makes actions unattributable and lets an agent do more than the person who asked could. The Cloud Adoption Framework guidance on agent security makes the same point: agents acting for users should respect delegated permissions, and autonomous agents should receive only what their approved activities require.

## Decision

1. **One identity per agent.** Each agent authenticates as itself, with its own credential and policy entry, an accountable owner and a risk class.
2. **Two modes of action.**
   - *Autonomous*: the agent acts under its own permissions only.
   - *Delegated*: the agent acts on behalf of a user. The call carries the user context, and effective permission is the **intersection** of the agent's permissions and the user's. An agent never gains rights its user lacks.
3. **Both identities are recorded.** The audit trail stores the agent and, when present, the user on whose behalf it acted.
4. **Tools can require delegation.** A tool marked `requires_delegation` is denied unless a user context is supplied.
5. **Credentials are rotated and revocable.** Static secrets support overlapping rotation; retirement revokes them immediately.

## Alternatives considered

- **Shared service account.** Simple, unattributable, over-privileged.
- **Pass through the user's token.** Attributable to the user but exposes the user's full reach to a model-driven component.

## Consequences

- Clear accountability and revocation per agent.
- Delegation requires the calling application to provide a verified user context; the gateway records it but trusts the calling application to have authenticated the user. A production deployment verifies a signed user assertion.
- Maps to platform features such as dedicated agent identities in an identity provider; this gateway stays neutral to the provider.
