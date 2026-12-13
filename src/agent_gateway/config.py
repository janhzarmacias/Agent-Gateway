"""Declarative gateway configuration (agent inventory, tool catalogue, rules, prices)."""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Risk(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"


class AgentStatus(str, Enum):
    active = "active"
    suspended = "suspended"
    retired = "retired"


class Autonomy(str, Enum):
    """Autonomy levels, see adr/0009-autonomy-levels.md."""

    L0 = "L0"  # advise only, no tools
    L1 = "L1"  # read
    L2 = "L2"  # act, low impact
    L3 = "L3"  # act with human approval
    L4 = "L4"  # act, reviewed afterwards

    @property
    def level(self) -> int:
        return int(self.value[1])


class ToolConfig(BaseModel):
    risk: Risk = Risk.low
    cost_usd: float = Field(default=0.0, ge=0)
    approvals_required: int = Field(default=1, ge=1, le=5)  # distinct approvers when approval applies
    requires_delegation: bool = False  # a user context (on_behalf_of) must accompany the call
    required_scope: str | None = None  # scope a delegated token needs for this tool


class ModelPrice(BaseModel):
    input_per_1k_usd: float = Field(ge=0)
    output_per_1k_usd: float = Field(ge=0)


class Condition(BaseModel):
    """A single comparison on one argument. Exactly one operator must be set."""

    model_config = ConfigDict(populate_by_name=True)

    arg: str
    gt: float | None = None
    gte: float | None = None
    lt: float | None = None
    lte: float | None = None
    eq: Any = None
    ne: Any = None
    in_: list[Any] | None = Field(default=None, alias="in")
    matches: str | None = None

    @model_validator(mode="after")
    def _one_operator(self) -> "Condition":
        set_ops = [
            name
            for name in ("gt", "gte", "lt", "lte", "eq", "ne", "in_", "matches")
            if getattr(self, name) is not None
        ]
        if len(set_ops) != 1:
            raise ValueError(f"condition on '{self.arg}' needs exactly one operator, got {set_ops}")
        return self


class ArgumentRule(BaseModel):
    name: str | None = None
    tool: str
    when: Condition
    then: Literal["deny", "approval"]
    approvals: int | None = Field(default=None, ge=1, le=5)  # minimum approvers when then=approval

    @model_validator(mode="after")
    def _approvals_only_with_approval(self) -> "ArgumentRule":
        if self.approvals is not None and self.then != "approval":
            raise ValueError("'approvals' only applies when then: approval")
        return self

    @property
    def label(self) -> str:
        return self.name or f"{self.tool}:{self.when.arg}"


class AgentConfig(BaseModel):
    owner: str
    risk: Risk
    autonomy: Autonomy = Autonomy.L2
    token_sha256: str | list[str]  # a list allows overlapping rotation
    delegation_actor: str | None = None  # last `act.sub` a delegated token must carry for this agent
    require_delegated_token: bool = False  # refuse the static token
    allowed_tools: list[str] = Field(default_factory=list)
    approval_required: list[str] = Field(default_factory=list)
    rules: list[ArgumentRule] = Field(default_factory=list)
    monthly_budget_usd: float = Field(gt=0)
    rate_limit_per_minute: int | None = Field(default=None, gt=0)
    status: AgentStatus = AgentStatus.active  # initial status; persisted state wins afterwards

    @field_validator("token_sha256")
    @classmethod
    def _digest_shape(cls, value: str | list[str]) -> str | list[str]:
        digests = [value] if isinstance(value, str) else value
        if not digests or any(len(d) != 64 for d in digests):
            raise ValueError("token_sha256 must be one or more 64-character SHA-256 hex digests")
        return value

    @property
    def digests(self) -> list[str]:
        return [self.token_sha256] if isinstance(self.token_sha256, str) else list(self.token_sha256)


class GatewayConfig(BaseModel):
    approval_ttl_seconds: int = Field(default=900, gt=0)
    tools: dict[str, ToolConfig]
    models: dict[str, ModelPrice] = Field(default_factory=dict)
    agents: dict[str, AgentConfig]

    @model_validator(mode="after")
    def _consistency(self) -> "GatewayConfig":
        for agent_id, agent in self.agents.items():
            granted = [*agent.allowed_tools, *agent.approval_required]
            for tool in granted:
                if tool not in self.tools:
                    raise ValueError(f"agent '{agent_id}' references unknown tool '{tool}'")
            for rule in agent.rules:
                if rule.tool not in granted:
                    raise ValueError(
                        f"agent '{agent_id}': rule '{rule.label}' targets '{rule.tool}', "
                        "which the agent is not granted"
                    )
            if agent.autonomy is Autonomy.L0 and granted:
                raise ValueError(f"agent '{agent_id}' is L0 (advise only) and must have no tools")
            needs_approval_tier = bool(agent.approval_required) or any(
                self.tools[t].risk is Risk.high for t in granted
            )
            if needs_approval_tier and agent.autonomy.level < 3:
                raise ValueError(
                    f"agent '{agent_id}' uses approvals or high-risk tools, so it must be L3 or above"
                )
        return self


def load_config(path: str | Path) -> GatewayConfig:
    with open(path, encoding="utf-8") as fh:
        return GatewayConfig.model_validate(yaml.safe_load(fh))
