"""Human-in-the-loop approvals.

The tool name and arguments are frozen when the request is created. Whoever
approves is approving exactly those arguments, never a later edit (this closes
the time-of-check/time-of-use gap; see docs/adr/0002).
"""

from __future__ import annotations

import copy
import threading
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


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
    reason: str
    created_at: float
    expires_at: float
    usage_cost_usd: float = 0.0
    status: ApprovalStatus = ApprovalStatus.pending
    decided_by: str | None = None
    decision_note: str | None = None
    result: dict[str, Any] | None = field(default=None)

    def public(self) -> dict[str, Any]:
        return {
            "approval_id": self.id,
            "agent_id": self.agent_id,
            "tool": self.tool,
            "arguments": self.arguments,
            "reason": self.reason,
            "status": self.status.value,
            "expires_at": self.expires_at,
            "decided_by": self.decided_by,
            "decision_note": self.decision_note,
            "result": self.result,
        }


class ApprovalStore:
    def __init__(self, ttl_seconds: int) -> None:
        self._ttl = ttl_seconds
        self._items: dict[str, Approval] = {}
        self._lock = threading.Lock()

    def create(
        self,
        *,
        agent_id: str,
        tool: str,
        arguments: dict[str, Any],
        reason: str,
        now: float,
        usage_cost_usd: float = 0.0,
    ) -> Approval:
        approval = Approval(
            id=uuid.uuid4().hex,
            agent_id=agent_id,
            tool=tool,
            arguments=copy.deepcopy(arguments),
            reason=reason,
            created_at=now,
            expires_at=now + self._ttl,
            usage_cost_usd=usage_cost_usd,
        )
        with self._lock:
            self._items[approval.id] = approval
        return approval

    def get(self, approval_id: str, now: float) -> Approval:
        with self._lock:
            approval = self._items.get(approval_id)
            if approval is None:
                raise ApprovalError("unknown_approval")
            self._expire_if_needed(approval, now)
            return approval

    def list_pending(self, now: float) -> list[Approval]:
        with self._lock:
            for approval in self._items.values():
                self._expire_if_needed(approval, now)
            return [a for a in self._items.values() if a.status is ApprovalStatus.pending]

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
        with self._lock:
            approval = self._items.get(approval_id)
            if approval is None:
                raise ApprovalError("unknown_approval")
            self._expire_if_needed(approval, now)
            if approval.status is not ApprovalStatus.pending:
                raise ApprovalError(f"approval_{approval.status.value}")
            approval.status = status
            approval.decided_by = decided_by
            approval.decision_note = note
            approval.result = result
            return approval

    @staticmethod
    def _expire_if_needed(approval: Approval, now: float) -> None:
        if approval.status is ApprovalStatus.pending and now >= approval.expires_at:
            approval.status = ApprovalStatus.expired
