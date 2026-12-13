"""Durable state (SQLite).

Approvals, approval votes, monthly spend, outcome counters and agent lifecycle
status survive restarts. All access goes through this class, so a different
backend (for example PostgreSQL for several replicas) replaces one module.

SQLite is a single-node store: it gives durability and transactions for one
gateway instance. Running several replicas needs a shared database behind this
same interface (see adr/0013-durable-state.md).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from typing import Any, Iterator

SCHEMA_VERSION = 1

_DDL = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    tool TEXT NOT NULL,
    arguments TEXT NOT NULL,
    on_behalf_of TEXT,
    reason TEXT NOT NULL,
    required INTEGER NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    usage_cost_usd REAL NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    decided_by TEXT,
    decision_note TEXT,
    result TEXT
);
CREATE INDEX IF NOT EXISTS approvals_status ON approvals(status);
CREATE TABLE IF NOT EXISTS approval_votes (
    approval_id TEXT NOT NULL REFERENCES approvals(id),
    approver TEXT NOT NULL,
    note TEXT,
    ts REAL NOT NULL,
    PRIMARY KEY (approval_id, approver)
);
CREATE TABLE IF NOT EXISTS spend (
    agent_id TEXT NOT NULL,
    period TEXT NOT NULL,
    amount_usd REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (agent_id, period)
);
CREATE TABLE IF NOT EXISTS counts (
    agent_id TEXT NOT NULL,
    outcome TEXT NOT NULL,
    n INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (agent_id, outcome)
);
CREATE TABLE IF NOT EXISTS agent_status (
    agent_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS idempotency (
    agent_id TEXT NOT NULL,
    key TEXT NOT NULL,
    args_digest TEXT NOT NULL,
    status_code INTEGER,
    body TEXT,
    PRIMARY KEY (agent_id, key)
);
"""


def dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


class Database:
    def __init__(self, path: str) -> None:
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys=ON")
        if path != ":memory:":
            self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=FULL")
        self._migrate()

    def _migrate(self) -> None:
        with self._lock:
            self._conn.executescript(_DDL)
            row = self._conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
            if row is None:
                self._conn.execute(
                    "INSERT INTO meta(key, value) VALUES('schema_version', ?)", (str(SCHEMA_VERSION),)
                )
            elif int(row["value"]) > SCHEMA_VERSION:
                raise RuntimeError("database was written by a newer gateway version")

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """Serialised write transaction."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")

    def query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ------------------------------------------------------------- idempotency
    def reserve_key(self, agent_id: str, key: str, digest: str) -> sqlite3.Row | None:
        """Claim the key before executing; return the existing row if it was already taken."""
        with self.tx() as c:
            row = c.execute("SELECT args_digest, status_code, body FROM idempotency WHERE agent_id=? AND key=?",
                            (agent_id, key)).fetchone()
            if row is None:
                c.execute("INSERT INTO idempotency(agent_id, key, args_digest) VALUES(?,?,?)",
                          (agent_id, key, digest))
            return row

    def settle_key(self, agent_id: str, key: str, status_code: int, body: Any) -> None:
        with self.tx() as c:
            if status_code in (200, 202):
                c.execute("UPDATE idempotency SET status_code=?, body=? WHERE agent_id=? AND key=?",
                          (status_code, dumps(body), agent_id, key))
            else:  # nothing was executed: the key can be used again
                c.execute("DELETE FROM idempotency WHERE agent_id=? AND key=?", (agent_id, key))

    # ------------------------------------------------------------ agent status
    def get_status(self, agent_id: str) -> str | None:
        rows = self.query("SELECT status FROM agent_status WHERE agent_id=?", (agent_id,))
        return rows[0]["status"] if rows else None

    def set_status(self, agent_id: str, status: str, now: float) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT INTO agent_status(agent_id, status, updated_at) VALUES(?,?,?) "
                "ON CONFLICT(agent_id) DO UPDATE SET status=excluded.status, updated_at=excluded.updated_at",
                (agent_id, status, now),
            )

    # ------------------------------------------------------------------- spend
    def get_spend(self, agent_id: str, period: str) -> float:
        rows = self.query("SELECT amount_usd FROM spend WHERE agent_id=? AND period=?", (agent_id, period))
        return rows[0]["amount_usd"] if rows else 0.0

    def add_spend(self, agent_id: str, period: str, amount: float) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT INTO spend(agent_id, period, amount_usd) VALUES(?,?,?) "
                "ON CONFLICT(agent_id, period) DO UPDATE SET amount_usd = amount_usd + excluded.amount_usd",
                (agent_id, period, amount),
            )

    def record_outcome(self, agent_id: str, period: str, amount: float, outcome: str) -> None:
        """Spend and outcome counter in ONE transaction: one durable commit per executed call."""
        with self.tx() as c:
            c.execute(
                "INSERT INTO spend(agent_id, period, amount_usd) VALUES(?,?,?) "
                "ON CONFLICT(agent_id, period) DO UPDATE SET amount_usd = amount_usd + excluded.amount_usd",
                (agent_id, period, amount),
            )
            c.execute(
                "INSERT INTO counts(agent_id, outcome, n) VALUES(?,?,1) "
                "ON CONFLICT(agent_id, outcome) DO UPDATE SET n = n + 1",
                (agent_id, outcome),
            )

    def spend_for_period(self, period: str) -> dict[str, float]:
        rows = self.query("SELECT agent_id, amount_usd FROM spend WHERE period=?", (period,))
        return {r["agent_id"]: r["amount_usd"] for r in rows}

    # ---------------------------------------------------------------- counters
    def incr(self, agent_id: str, outcome: str) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT INTO counts(agent_id, outcome, n) VALUES(?,?,1) "
                "ON CONFLICT(agent_id, outcome) DO UPDATE SET n = n + 1",
                (agent_id, outcome),
            )

    def counts(self, agent_id: str | None = None) -> dict[str, dict[str, int]]:
        if agent_id is None:
            rows = self.query("SELECT agent_id, outcome, n FROM counts")
        else:
            rows = self.query("SELECT agent_id, outcome, n FROM counts WHERE agent_id=?", (agent_id,))
        out: dict[str, dict[str, int]] = {}
        for r in rows:
            out.setdefault(r["agent_id"], {})[r["outcome"]] = r["n"]
        return out
