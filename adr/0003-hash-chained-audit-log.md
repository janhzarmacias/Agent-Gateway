# ADR 0003: Hash-chained audit log that stores digests, not payloads

- Status: accepted
- Date: 2026-12-01

## Context

We must be able to show what agents did and detect after-the-fact edits to that record. Tool arguments often contain personal or confidential data that should not be copied into logs.

## Decision

- Write every decision as one JSON line in an append-only file, flushed and synced on each write.
- Each record carries `seq`, `prev_hash` and its own `hash` (SHA-256 over the canonical record). Editing, deleting or reordering any record breaks the chain, and `GET /v1/audit/verify` reports the first bad sequence number.
- Store a **digest** of the arguments, not the arguments.

## Alternatives considered

- **Plain application logs.** Easy to alter silently.
- **Database with append-only permissions.** Reasonable in production, but ties the reference to a specific store and still needs integrity checking.
- **Transparency log or blockchain.** Stronger guarantees, far more machinery than this problem needs today.

## Consequences

- Tamper-**evident**, not tamper-proof: someone who can rewrite the whole file can recompute a valid chain. Mitigation is to publish or anchor the head hash outside the gateway's control (write-once storage, a second system) and verify against it. Planned.
- Digests let an investigator confirm a suspected payload by hashing it, but the log cannot be used to read arguments. This favours privacy; if full forensics is needed, add encrypted payload storage under separate access control.
- Single-writer design; a multi-replica deployment needs a shared, ordered store.
