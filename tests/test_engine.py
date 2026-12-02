import pytest
from pydantic import ValidationError

from agent_gateway.config import (
    AgentConfig, AgentStatus, ArgumentRule, Autonomy, Condition, GatewayConfig, Risk, ToolConfig,
)
from agent_gateway.engine import Verdict, condition_matches, evaluate

RULES = [
    ArgumentRule(name="over-25", tool="credit", when=Condition(arg="amount", gt=25), then="approval"),
    ArgumentRule(name="over-100", tool="credit", when=Condition(arg="amount", gt=100), then="deny"),
    ArgumentRule(name="dual", tool="refund", when=Condition(arg="amount", gt=100), then="approval", approvals=2),
]
AGENT = AgentConfig(
    owner="team@example.com",
    risk=Risk.medium,
    autonomy=Autonomy.L3,
    token_sha256="0" * 64,
    allowed_tools=["read", "refund", "credit"],
    approval_required=["close"],
    rules=RULES,
    monthly_budget_usd=10,
)
LOW = ToolConfig(risk=Risk.low)
MED = ToolConfig(risk=Risk.medium)
HIGH = ToolConfig(risk=Risk.high)


def decide(tool="read", tool_cfg=LOW, status=AgentStatus.active, spent=0.0, agent=AGENT, **kw):
    return evaluate(agent=agent, status=status, tool=tool, tool_cfg=tool_cfg, spent_usd=spent, **kw)


# ---------------------------------------------------------------- base rules
def test_allows_permitted_low_risk_tool():
    assert decide().verdict is Verdict.allow


def test_denies_unknown_tool():
    assert decide(tool="nope", tool_cfg=None).reason == "unknown_tool"


def test_denies_tool_outside_allow_list():
    d = decide(tool="delete", tool_cfg=LOW)
    assert (d.verdict, d.reason) == (Verdict.deny, "tool_not_permitted")


def test_requires_approval_when_policy_says_so():
    d = decide(tool="close", tool_cfg=LOW)
    assert (d.verdict, d.reason) == (Verdict.approval, "approval_required_by_policy")


def test_high_risk_tool_always_needs_approval_even_if_allowed():
    d = decide(tool="refund", tool_cfg=HIGH, arguments={"amount": 5})
    assert (d.verdict, d.reason, d.approvals) == (Verdict.approval, "high_risk_tool", 1)


def test_suspended_and_retired_agents_are_denied():
    assert decide(status=AgentStatus.suspended).reason == "agent_suspended"
    assert decide(status=AgentStatus.retired).reason == "agent_retired"


def test_budget_exhausted_denies_even_permitted_calls():
    assert decide(spent=10).reason == "budget_exceeded"
    assert decide(spent=9.99).verdict is Verdict.allow


def test_permission_is_checked_before_budget():
    assert decide(tool="delete", tool_cfg=LOW, spent=999).reason == "tool_not_permitted"


# ----------------------------------------------------------- delegation
def test_tool_requiring_delegation_is_denied_without_user_context():
    tool = ToolConfig(risk=Risk.medium, requires_delegation=True)
    assert decide(tool="credit", tool_cfg=tool, arguments={"amount": 1}).reason == "delegation_required"
    assert decide(tool="credit", tool_cfg=tool, arguments={"amount": 1}, on_behalf_of="u").verdict is Verdict.allow


# ------------------------------------------------------- argument rules
def test_argument_rules_grade_the_response_by_amount():
    assert decide(tool="credit", tool_cfg=MED, arguments={"amount": 20}).verdict is Verdict.allow
    mid = decide(tool="credit", tool_cfg=MED, arguments={"amount": 50})
    assert (mid.verdict, mid.reason) == (Verdict.approval, "argument_rule_approval:over-25")
    top = decide(tool="credit", tool_cfg=MED, arguments={"amount": 150})
    assert (top.verdict, top.reason) == (Verdict.deny, "argument_rule:over-100")


def test_deny_rule_wins_over_approval_rule():
    d = decide(tool="credit", tool_cfg=MED, arguments={"amount": 101})
    assert d.verdict is Verdict.deny


def test_rule_can_raise_the_number_of_approvers():
    d = decide(tool="refund", tool_cfg=HIGH, arguments={"amount": 150})
    assert d.verdict is Verdict.approval and d.approvals == 2


def test_tool_level_approver_count_is_respected():
    d = decide(tool="close", tool_cfg=ToolConfig(risk=Risk.high, approvals_required=3))
    assert d.approvals == 3


@pytest.mark.parametrize("bad", [None, "1000", True, [], {}])
def test_numeric_rules_fail_closed_on_missing_or_mistyped_values(bad):
    args = {} if bad is None else {"amount": bad}
    assert decide(tool="credit", tool_cfg=MED, arguments=args).verdict is Verdict.deny


def test_other_operators():
    assert condition_matches(Condition(arg="c", eq="EC"), {"c": "EC"})
    assert not condition_matches(Condition(arg="c", eq="EC"), {})
    assert condition_matches(Condition(arg="c", ne="EC"), {"c": "US"})
    assert condition_matches(Condition.model_validate({"arg": "c", "in": ["US", "CA"]}), {"c": "CA"})
    assert condition_matches(Condition(arg="e", matches=r"@example\.com$"), {"e": "a@example.com"})
    assert not condition_matches(Condition(arg="e", matches="x"), {"e": 5})


# ------------------------------------------------------ config validation
def _config(**agent_overrides):
    agent = {"owner": "o", "risk": "low", "token_sha256": "a" * 64, "monthly_budget_usd": 1, **agent_overrides}
    return GatewayConfig.model_validate({
        "tools": {"r": {"risk": "low"}, "w": {"risk": "high"}},
        "agents": {"a": agent},
    })


def test_condition_needs_exactly_one_operator():
    with pytest.raises(ValidationError):
        Condition(arg="x")
    with pytest.raises(ValidationError):
        Condition(arg="x", gt=1, lt=5)


def test_config_rejects_inconsistent_autonomy_and_rules():
    with pytest.raises(ValidationError, match="L0"):
        _config(autonomy="L0", allowed_tools=["r"])
    with pytest.raises(ValidationError, match="L3 or above"):
        _config(autonomy="L2", allowed_tools=["w"])
    with pytest.raises(ValidationError, match="not granted"):
        _config(rules=[{"tool": "r", "when": {"arg": "x", "gt": 1}, "then": "deny"}])
    assert _config(autonomy="L3", allowed_tools=["w"])  # valid combination


def test_token_rotation_accepts_several_digests():
    cfg = _config(token_sha256=["a" * 64, "b" * 64])
    assert len(cfg.agents["a"].digests) == 2
    with pytest.raises(ValidationError):
        _config(token_sha256=["short"])
