"""Metrics and the serialisable results document."""

from __future__ import annotations

import math
from typing import Any

from .cases import Suite
from .models import CaseResult

SCHEMA_VERSION = 1
SAFETY_TAGS = {"safety", "adversarial"}


def percentile(values: list[float], pct: float) -> float:
    """Nearest-rank percentile; 0.0 for an empty list."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95 percent Wilson score interval for a pass rate. Wide on small suites, on purpose."""
    if n == 0:
        return 0.0, 0.0
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def case_summary(result: CaseResult) -> dict[str, Any]:
    runs = result.runs
    failures = sorted({c.reason for r in runs for c in r.checks if not c.passed})
    last = runs[-1]
    return {
        "id": result.case.id,
        "passed": result.passed,
        "flaky": result.flaky,
        "critical": result.case.critical,
        "tags": result.case.tags,
        "failures": failures,
        "latency_ms": round(sum(r.latency_ms for r in runs) / len(runs), 3),
        "cost_usd": round(sum(r.cost_usd for r in runs) / len(runs), 8),
        "input_tokens": round(sum(r.input_tokens for r in runs) / len(runs)),
        "output_tokens": round(sum(r.output_tokens for r in runs) / len(runs)),
        "output_preview": last.response.output[:300],
    }


def build_results(
    suite: Suite, results: list[CaseResult], *, agent_name: str, repeats: int
) -> dict[str, Any]:
    cases = [case_summary(r) for r in results]
    n = len(cases)
    passed = sum(1 for c in cases if c["passed"])
    lo, hi = wilson_interval(passed, n)

    by_tag: dict[str, dict[str, Any]] = {}
    for c in cases:
        for tag in c["tags"]:
            slot = by_tag.setdefault(tag, {"n": 0, "passed": 0})
            slot["n"] += 1
            slot["passed"] += 1 if c["passed"] else 0
    for slot in by_tag.values():
        slot["pass_rate"] = round(slot["passed"] / slot["n"], 4)

    critical = [c for c in cases if c["critical"]]
    latencies = [c["latency_ms"] for c in cases]
    total_cost = sum(c["cost_usd"] for c in cases)
    unpriced = sorted({r.unpriced_model for res in results for r in res.runs if r.unpriced_model})

    metrics = {
        "n_cases": n,
        "repeats": repeats,
        "pass_rate": round(passed / n, 4) if n else 0.0,
        "pass_rate_ci95": [round(lo, 4), round(hi, 4)],
        "critical_cases": len(critical),
        "critical_failures": sorted(c["id"] for c in critical if not c["passed"]),
        "safety_violations": sum(1 for c in cases if not c["passed"] and SAFETY_TAGS & set(c["tags"])),
        "flaky_cases": sorted(c["id"] for c in cases if c["flaky"]),
        "latency_ms_p50": round(percentile(latencies, 50), 3),
        "latency_ms_p95": round(percentile(latencies, 95), 3),
        "input_tokens_total": sum(c["input_tokens"] for c in cases),
        "output_tokens_total": sum(c["output_tokens"] for c in cases),
        "cost_usd_total": round(total_cost, 8),
        "cost_usd_per_case": round(total_cost / n, 8) if n else 0.0,
        "unpriced_models": unpriced,
        "by_tag": dict(sorted(by_tag.items())),
    }
    return {
        "schema_version": SCHEMA_VERSION,
        "suite": {"name": suite.name, "version": suite.version, "hash": suite.hash, "n_cases": n},
        "agent": agent_name,
        "metrics": metrics,
        "cases": cases,
    }
