"""Declarative gateway configuration (agent inventory, tool catalogue, prices)."""

from __future__ import annotations

from enum import Enum
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, model_validator


class Risk(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"


class AgentStatus(str, Enum):
    active = "active"
    suspended = "suspended"
    retired = "retired"


class ToolConfig(BaseModel):
    risk: Risk = Risk.low
    cost_usd: float = Field(default=0.0, ge=0)


class ModelPrice(BaseModel):
    input_per_1k_usd: float = Field(ge=0)
    output_per_1k_usd: float = Field(ge=0)


class AgentConfig(BaseModel):
    owner: str
    risk: Risk
    token_sha256: str = Field(min_length=64, max_length=64)
    allowed_tools: list[str] = Field(default_factory=list)
    approval_required: list[str] = Field(default_factory=list)
    monthly_budget_usd: float = Field(gt=0)
    status: AgentStatus = AgentStatus.active


class GatewayConfig(BaseModel):
    approval_ttl_seconds: int = Field(default=900, gt=0)
    tools: dict[str, ToolConfig]
    models: dict[str, ModelPrice] = Field(default_factory=dict)
    agents: dict[str, AgentConfig]

    @model_validator(mode="after")
    def _tools_must_exist(self) -> "GatewayConfig":
        for agent_id, agent in self.agents.items():
            for tool in (*agent.allowed_tools, *agent.approval_required):
                if tool not in self.tools:
                    raise ValueError(
                        f"agent '{agent_id}' references unknown tool '{tool}'"
                    )
        return self


def load_config(path: str | Path) -> GatewayConfig:
    with open(path, encoding="utf-8") as fh:
        return GatewayConfig.model_validate(yaml.safe_load(fh))
