from agent_gateway.config import AgentConfig, AgentStatus, Risk, ToolConfig
from agent_gateway.engine import Verdict, evaluate

AGENT = AgentConfig(
    owner="team@example.com",
    risk=Risk.medium,
    token_sha256="0" * 64,
    allowed_tools=["read", "refund"],
    approval_required=["close"],
    monthly_budget_usd=10,
)
LOW = ToolConfig(risk=Risk.low)
HIGH = ToolConfig(risk=Risk.high)


def decide(tool="read", tool_cfg=LOW, status=AgentStatus.active, spent=0.0, agent=AGENT):
    return evaluate(agent=agent, status=status, tool=tool, tool_cfg=tool_cfg, spent_usd=spent)


def test_allows_permitted_low_risk_tool():
    d = decide()
    assert d.verdict is Verdict.allow


def test_denies_unknown_tool():
    assert decide(tool="nope", tool_cfg=None).reason == "unknown_tool"


def test_denies_tool_outside_allow_list():
    d = decide(tool="delete", tool_cfg=LOW)
    assert (d.verdict, d.reason) == (Verdict.deny, "tool_not_permitted")


def test_requires_approval_when_policy_says_so():
    d = decide(tool="close", tool_cfg=LOW)
    assert (d.verdict, d.reason) == (Verdict.approval, "approval_required_by_policy")


def test_high_risk_tool_always_needs_approval_even_if_allowed():
    d = decide(tool="refund", tool_cfg=HIGH)
    assert (d.verdict, d.reason) == (Verdict.approval, "high_risk_tool")


def test_suspended_and_retired_agents_are_denied():
    assert decide(status=AgentStatus.suspended).reason == "agent_suspended"
    assert decide(status=AgentStatus.retired).reason == "agent_retired"


def test_budget_exhausted_denies_even_permitted_calls():
    assert decide(spent=10).reason == "budget_exceeded"
    assert decide(spent=9.99).verdict is Verdict.allow


def test_permission_is_checked_before_budget():
    # An unauthorised call must not reveal budget state.
    assert decide(tool="delete", tool_cfg=LOW, spent=999).reason == "tool_not_permitted"
