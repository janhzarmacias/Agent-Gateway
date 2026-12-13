# ADR 0015: Delegated tokens and idempotency keys

**Status:** accepted

**Context.** Agents authenticated with a static token and declared `on_behalf_of` themselves, and a retried call could execute twice.

**Decision.** Accept RS256 delegated tokens (`sub` + `act`, audience, scope, amount and resource caps) from a configured issuer; `on_behalf_of` comes from the token. An agent can be set to `require_delegated_token`. A call with an `operation_key` argument is stored and replayed instead of executed again; the same key with different arguments is refused.

**Consequences.** The issuer's key is now as sensitive as an agent credential. Keys are read from a file (no remote JWKS). Idempotency is per process and database, so it assumes a single replica (adr/0013). A crash between executing and storing leaves the key marked in progress and later calls get 409: an operator has to check the audit log.
