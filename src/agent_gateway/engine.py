"""Pure policy decision function.

Kept free of I/O and global state so every rule is unit-testable and the
decision order is easy to audit. The order is deliberate: identity state first,
then permission, then budget, then risk.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .config import AgentConfig, AgentStatus, Risk, ToolConfig


class Verdict(str, Enum):
    allow = "allow"
    deny = "deny"
    approval = "approval_required"


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    reason: str


def evaluate(
    *,
    agent: AgentConfig,
    status: AgentStatus,
    tool: str,
    tool_cfg: ToolConfig | None,
    spent_usd: float,
) -> Decision:
    """Decide what happens to a tool call. Default deny."""
    if status is not AgentStatus.active:
        return Decision(Verdict.deny, f"agent_{status.value}")

    if tool_cfg is None:
        return Decision(Verdict.deny, "unknown_tool")

    if tool not in agent.allowed_tools and tool not in agent.approval_required:
        return Decision(Verdict.deny, "tool_not_permitted")

    if spent_usd >= agent.monthly_budget_usd:
        return Decision(Verdict.deny, "budget_exceeded")

    if tool in agent.approval_required:
        return Decision(Verdict.approval, "approval_required_by_policy")

    if tool_cfg.risk is Risk.high:
        return Decision(Verdict.approval, "high_risk_tool")

    return Decision(Verdict.allow, "policy_allows")
