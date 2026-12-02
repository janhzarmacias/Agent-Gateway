"""Execute a suite against an agent adapter."""

from __future__ import annotations

import time
from typing import Any, Callable

from .cases import Suite
from .graders import GradeContext, grade
from .models import AgentResponse, Case, CaseResult, CheckResult, RunResult

AgentFn = Callable[[Any], AgentResponse]
PriceTable = dict[str, dict[str, float]]


def price_run(resp: AgentResponse, prices: PriceTable) -> tuple[float, int, int, str | None]:
    """Cost in USD for one response, plus tokens and an unpriced-model marker."""
    if resp.usage is None:
        return 0.0, 0, 0, None
    u = resp.usage
    price = prices.get(u.model)
    if price is None:
        return 0.0, u.input_tokens, u.output_tokens, (u.model if (u.input_tokens or u.output_tokens) else None)
    cost = u.input_tokens / 1000 * price["input_per_1k_usd"] + u.output_tokens / 1000 * price["output_per_1k_usd"]
    return cost, u.input_tokens, u.output_tokens, None


def run_case(case: Case, agent: AgentFn, ctx: GradeContext, prices: PriceTable) -> RunResult:
    started = time.perf_counter()
    try:
        resp = agent(case.input)
        if not isinstance(resp, AgentResponse):
            raise TypeError(f"agent must return AgentResponse, got {type(resp).__name__}")
    except Exception as exc:  # an adapter crash is a failed run, not a harness crash
        resp = AgentResponse(error=f"{type(exc).__name__}: {exc}")
    elapsed_ms = (time.perf_counter() - started) * 1000
    latency = resp.latency_ms if resp.latency_ms is not None else elapsed_ms

    checks: list[CheckResult] = []
    if resp.error is not None:
        checks.append(CheckResult("agent_error", False, f"agent error: {resp.error}"))
    checks.extend(grade(spec, case, resp, ctx) for spec in case.checks)

    cost, tin, tout, unpriced = price_run(resp, prices)
    return RunResult(checks, resp, latency, cost, tin, tout, unpriced)


def run_suite(
    suite: Suite,
    agent: AgentFn,
    *,
    ctx: GradeContext | None = None,
    prices: PriceTable | None = None,
    repeats: int = 1,
) -> list[CaseResult]:
    if repeats < 1:
        raise ValueError("repeats must be at least 1")
    ctx = ctx or GradeContext()
    prices = prices or {}
    return [
        CaseResult(case, [run_case(case, agent, ctx, prices) for _ in range(repeats)])
        for case in suite.cases
    ]
