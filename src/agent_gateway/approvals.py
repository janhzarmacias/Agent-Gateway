"""Human-in-the-loop approvals, with dual control and durable state.

The tool name and arguments are frozen when the request is created. Whoever
approves is approving exactly those arguments, never a later edit (this closes
the time-of-check/time-of-use gap; see adr/0002). When a call needs more than
one approver, each must be a distinct, verified identity (see adr/0014).
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from .db import Database, dumps


class ApprovalStatus(str, Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    expired = "expired"


class ApprovalError(Exception):
    """Raised for unknown ids or illegal state transitions."""


@dataclass
class Approval:
    id: str
    agent_id: str
    tool: str
    arguments: dict[str, Any]
    on_behalf_of: str | None
    reason: str
    required: int
    created_at: float
    expires_at: float
    usage_cost_usd: float = 0.0
    status: ApprovalStatus = ApprovalStatus.pending
    decided_by: str | None = None
    decision_note: str | None = None
    result: dict[str, Any] | None = None
    approvers: list[str] = field(default_factory=list)

    def public(self) -> dict[str, Any]:
        return {
            "approval_id": self.id,
            "agent_id": self.agent_id,
            "tool": self.tool,
            "arguments": self.arguments,
            "on_behalf_of": self.on_behalf_of,
            "reason": self.reason,
            "status": self.status.value,
            "approvals_required": self.required,
            "approvals_received": len(self.approvers),
            "approvers": list(self.approvers),
            "expires_at": self.expires_at,
            "decided_by": self.decided_by,
            "decision_note": self.decision_note,
            "result": self.result,
        }


def _row_to_approval(row, approvers: list[str]) -> Approval:
    return Approval(
        id=row["id"],
        agent_id=row["agent_id"],
        tool=row["tool"],
        arguments=json.loads(row["arguments"]),
        on_behalf_of=row["on_behalf_of"],
        reason=row["reason"],
        required=row["required"],
        created_at=row["created_at"],
        expires_at=row["expires_at"],
        usage_cost_usd=row["usage_cost_usd"],
        status=ApprovalStatus(row["status"]),
        decided_by=row["decided_by"],
        decision_note=row["decision_note"],
        result=json.loads(row["result"]) if row["result"] else None,
        approvers=approvers,
    )


class ApprovalStore:
    def __init__(self, ttl_seconds: int, db: Database) -> None:
        self._ttl = ttl_seconds
        self._db = db

    # --------------------------------------------------------------- internals
    def _load(self, approval_id: str) -> Approval | None:
        rows = self._db.query("SELECT * FROM approvals WHERE id=?", (approval_id,))
        if not rows:
            return None
        votes = self._db.query(
            "SELECT approver FROM approval_votes WHERE approval_id=? ORDER BY ts, approver", (approval_id,)
        )
        return _row_to_approval(rows[0], [v["approver"] for v in votes])

    def _expire_if_needed(self, approval: Approval, now: float) -> Approval:
        if approval.status is ApprovalStatus.pending and now >= approval.expires_at:
            with self._db.tx() as c:
                c.execute(
                    "UPDATE approvals SET status='expired' WHERE id=? AND status='pending'", (approval.id,)
                )
            approval.status = ApprovalStatus.expired
        return approval

    # ------------------------------------------------------------------ public
    def create(
        self,
        *,
        agent_id: str,
        tool: str,
        arguments: dict[str, Any],
        reason: str,
        now: float,
        required: int = 1,
        on_behalf_of: str | None = None,
        usage_cost_usd: float = 0.0,
    ) -> Approval:
        approval_id = uuid.uuid4().hex
        with self._db.tx() as c:
            c.execute(
                "INSERT INTO approvals(id, agent_id, tool, arguments, on_behalf_of, reason, required, "
                "created_at, expires_at, usage_cost_usd, status) VALUES(?,?,?,?,?,?,?,?,?,?,'pending')",
                (approval_id, agent_id, tool, dumps(arguments), on_behalf_of, reason, required,
                 now, now + self._ttl, usage_cost_usd),
            )
        created = self._load(approval_id)
        assert created is not None
        return created

    def get(self, approval_id: str, now: float) -> Approval:
        approval = self._load(approval_id)
        if approval is None:
            raise ApprovalError("unknown_approval")
        return self._expire_if_needed(approval, now)

    def list_pending(self, now: float) -> list[Approval]:
        rows = self._db.query("SELECT id FROM approvals WHERE status='pending' ORDER BY created_at")
        items = [self.get(r["id"], now) for r in rows]
        return [a for a in items if a.status is ApprovalStatus.pending]

    def count_pending(self, now: float) -> int:
        return len(self.list_pending(now))

    def add_vote(self, approval_id: str, approver: str, note: str | None, now: float) -> Approval:
        """Record one approver's yes. Distinct approvers only; pending approvals only."""
        approval = self.get(approval_id, now)
        if approval.status is not ApprovalStatus.pending:
            raise ApprovalError(f"approval_{approval.status.value}")
        if approver in approval.approvers:
            raise ApprovalError("duplicate_approver")
        with self._db.tx() as c:
            c.execute(
                "INSERT INTO approval_votes(approval_id, approver, note, ts) VALUES(?,?,?,?)",
                (approval_id, approver, note, now),
            )
        return self.get(approval_id, now)

    def resolve(
        self,
        approval_id: str,
        *,
        status: ApprovalStatus,
        decided_by: str,
        note: str | None,
        now: float,
        result: dict[str, Any] | None = None,
    ) -> Approval:
        approval = self.get(approval_id, now)
        if approval.status is not ApprovalStatus.pending:
            raise ApprovalError(f"approval_{approval.status.value}")
        with self._db.tx() as c:
            c.execute(
                "UPDATE approvals SET status=?, decided_by=?, decision_note=?, result=? "
                "WHERE id=? AND status='pending'",
                (status.value, decided_by, note, dumps(result) if result is not None else None, approval_id),
            )
        return self.get(approval_id, now)
