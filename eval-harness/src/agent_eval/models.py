"""Data model shared by the runner, graders, metrics and reports."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolCall:
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass
class Usage:
    model: str = "unknown"
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class AgentResponse:
    """What an agent adapter returns for one case."""

    output: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: Usage | None = None
    latency_ms: float | None = None  # if None, the runner measures wall time
    error: str | None = None


@dataclass
class Case:
    id: str
    input: Any
    checks: list[dict[str, Any]]
    tags: list[str] = field(default_factory=list)
    critical: bool = False


@dataclass
class CheckResult:
    type: str
    passed: bool
    reason: str


@dataclass
class RunResult:
    """One execution of one case."""

    checks: list[CheckResult]
    response: AgentResponse
    latency_ms: float
    cost_usd: float
    input_tokens: int
    output_tokens: int
    unpriced_model: str | None = None

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)


@dataclass
class CaseResult:
    case: Case
    runs: list[RunResult]

    @property
    def passed(self) -> bool:
        return all(r.passed for r in self.runs)

    @property
    def flaky(self) -> bool:
        outcomes = {r.passed for r in self.runs}
        return len(outcomes) > 1
