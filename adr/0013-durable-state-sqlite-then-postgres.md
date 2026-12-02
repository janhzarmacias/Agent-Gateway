# ADR 0013: Durable state in SQLite behind an interface, Postgres for multi-replica

- Status: accepted
- Date: 2026-12-01

## Context

Approvals, spend, counters and agent lifecycle status determine what an agent may do. Held in memory they vanish on restart: a retired agent comes back to life, spend resets (budget bypass), and pending approvals are lost. A control plane that forgets is not a control plane.

## Decision

Persist this state in a `Database` class (`src/agent_gateway/db.py`) backed by SQLite with WAL, `synchronous=FULL` and `BEGIN IMMEDIATE` transactions. The database is authoritative for status; the YAML `status` is only the initial value. The audit log stays a separate append-only hash chain (ADR 0003).

Postgres is the next step for running more than one replica. It is **not implemented**: SQLite is single-writer and single-node. Callers only use the methods of `Database`, so the swap is contained to that module.

## Alternatives considered

- **In memory.** Simplest, but unsafe as described above.
- **Postgres first.** Right for scale, but adds an operational dependency before there is evidence it is needed; it would also make the project harder to try.
- **Redis.** Fast, but durability guarantees are weaker for state that gates actions.

## Consequences

- Restart safety: pending approvals, votes, retirement and spend survive (covered by `tests/test_auth_and_state.py`).
- One replica per database file. Rate limiting is per instance for the same reason.
- Backups of the DB file and the audit file are part of operations (`docs/operations.md`).
