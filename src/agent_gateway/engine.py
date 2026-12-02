"""Pure policy decision function.

Kept free of I/O and global state so every rule is unit-testable and the
decision order is easy to audit. The order is deliberate:

    agent status -> tool catalogue -> permission -> delegation -> budget
    -> argument deny rules -> approval (policy, risk, argument rules) -> allow
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any

from .config import AgentConfig, AgentStatus, ArgumentRule, Condition, Risk, ToolConfig


class Verdict(str, Enum):
    allow = "allow"
    deny = "deny"
    approval = "approval_required"


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    reason: str
    approvals: int = 1  # distinct approvers needed when verdict is approval


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def condition_matches(cond: Condition, arguments: dict[str, Any]) -> bool:
    """Evaluate one condition.

    Numeric operators fail closed: a missing or non-numeric argument counts as a
    match, so a rule on a ceiling cannot be dodged by omitting or mistyping the value.
    Other operators do not match a missing argument.
    """
    present = cond.arg in arguments
    value = arguments.get(cond.arg)

    numeric_ops = (
        ("gt", cond.gt, lambda v, t: v > t),
        ("gte", cond.gte, lambda v, t: v >= t),
        ("lt", cond.lt, lambda v, t: v < t),
        ("lte", cond.lte, lambda v, t: v <= t),
    )
    for _name, threshold, compare in numeric_ops:
        if threshold is not None:
            if not present or not _is_number(value):
                return True
            return compare(value, threshold)

    if not present:
        return False
    if cond.eq is not None:
        return value == cond.eq
    if cond.ne is not None:
        return value != cond.ne
    if cond.in_ is not None:
        return value in cond.in_
    if cond.matches is not None:
        return isinstance(value, str) and re.search(cond.matches, value) is not None
    return False


def _matching(rules: list[ArgumentRule], tool: str, arguments: dict[str, Any]) -> list[ArgumentRule]:
    return [r for r in rules if r.tool == tool and condition_matches(r.when, arguments)]


def evaluate(
    *,
    agent: AgentConfig,
    status: AgentStatus,
    tool: str,
    tool_cfg: ToolConfig | None,
    spent_usd: float,
    arguments: dict[str, Any] | None = None,
    on_behalf_of: str | None = None,
) -> Decision:
    """Decide what happens to a tool call. Default deny."""
    arguments = arguments or {}

    if status is not AgentStatus.active:
        return Decision(Verdict.deny, f"agent_{status.value}")

    if tool_cfg is None:
        return Decision(Verdict.deny, "unknown_tool")

    if tool not in agent.allowed_tools and tool not in agent.approval_required:
        return Decision(Verdict.deny, "tool_not_permitted")

    if tool_cfg.requires_delegation and not on_behalf_of:
        return Decision(Verdict.deny, "delegation_required")

    if spent_usd >= agent.monthly_budget_usd:
        return Decision(Verdict.deny, "budget_exceeded")

    matched = _matching(agent.rules, tool, arguments)
    for rule in matched:
        if rule.then == "deny":
            return Decision(Verdict.deny, f"argument_rule:{rule.label}")

    approval_rules = [r for r in matched if r.then == "approval"]
    needed = max([tool_cfg.approvals_required, *[r.approvals or 1 for r in approval_rules]])

    if tool in agent.approval_required:
        return Decision(Verdict.approval, "approval_required_by_policy", needed)

    if tool_cfg.risk is Risk.high:
        return Decision(Verdict.approval, "high_risk_tool", needed)

    if approval_rules:
        return Decision(Verdict.approval, f"argument_rule_approval:{approval_rules[0].label}", needed)

    return Decision(Verdict.allow, "policy_allows")
