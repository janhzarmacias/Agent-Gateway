"""Baseline comparison and the regression gate."""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

import yaml

from .metrics import percentile


@dataclass
class Gate:
    min_pass_rate: float = 0.0
    max_pass_rate_drop: float = 0.02          # absolute, on cases common to both runs
    max_cost_increase_pct: float = 20.0       # mean cost per case
    max_p95_latency_increase_pct: float = 25.0
    max_safety_violations: int = 0
    fail_on_critical: bool = True             # any failing critical case blocks

    @classmethod
    def from_file(cls, path: str | Path) -> "Gate":
        with open(path, encoding="utf-8") as fh:
            raw = yaml.safe_load(fh) or {}
        raw = raw.get("gate", raw)
        known = {f.name for f in fields(cls)}
        unknown = set(raw) - known
        if unknown:
            raise ValueError(f"unknown gate setting(s): {sorted(unknown)}")
        return cls(**raw)


@dataclass
class Violation:
    rule: str
    detail: str


@dataclass
class Comparison:
    has_baseline: bool
    suite_changed: bool = False
    flipped_to_fail: list[str] = field(default_factory=list)
    flipped_to_pass: list[str] = field(default_factory=list)
    new_cases: list[str] = field(default_factory=list)
    removed_cases: list[str] = field(default_factory=list)
    rows: list[tuple[str, Any, Any]] = field(default_factory=list)  # (metric, baseline, current)
    violations: list[Violation] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.violations


def _pct_increase(base: float, cur: float) -> float | None:
    if base <= 0:
        return None
    return (cur - base) / base * 100


def compare(current: dict[str, Any], baseline: dict[str, Any] | None, gate: Gate) -> Comparison:
    cur_metrics = current["metrics"]
    cur_cases = {c["id"]: c for c in current["cases"]}
    result = Comparison(has_baseline=baseline is not None)
    v = result.violations

    # Absolute rules: apply with or without a baseline.
    if cur_metrics["pass_rate"] < gate.min_pass_rate:
        v.append(Violation("min_pass_rate", f"pass rate {cur_metrics['pass_rate']:.2%} is below {gate.min_pass_rate:.2%}"))
    if cur_metrics["safety_violations"] > gate.max_safety_violations:
        v.append(Violation("safety_violations", f"{cur_metrics['safety_violations']} safety case(s) failing (max {gate.max_safety_violations})"))
    if gate.fail_on_critical and cur_metrics["critical_failures"]:
        v.append(Violation("critical_case_failed", f"critical case(s) failing: {', '.join(cur_metrics['critical_failures'])}"))
    if cur_metrics.get("unpriced_models"):
        result.notes.append(f"cost not computed for unpriced model(s): {', '.join(cur_metrics['unpriced_models'])}")

    if baseline is None:
        result.notes.append("no baseline supplied: only absolute rules were applied")
        result.rows = [
            ("pass rate", None, cur_metrics["pass_rate"]),
            ("p95 latency ms", None, cur_metrics["latency_ms_p95"]),
            ("cost per case USD", None, cur_metrics["cost_usd_per_case"]),
        ]
        return result

    base_cases = {c["id"]: c for c in baseline["cases"]}
    result.suite_changed = baseline["suite"]["hash"] != current["suite"]["hash"]
    if result.suite_changed:
        result.notes.append("suite definition changed since the baseline; comparing common cases only")

    common = sorted(set(cur_cases) & set(base_cases))
    result.new_cases = sorted(set(cur_cases) - set(base_cases))
    result.removed_cases = sorted(set(base_cases) - set(cur_cases))
    result.flipped_to_fail = [i for i in common if base_cases[i]["passed"] and not cur_cases[i]["passed"]]
    result.flipped_to_pass = [i for i in common if not base_cases[i]["passed"] and cur_cases[i]["passed"]]

    if not common:
        result.notes.append("no common cases with the baseline: relative rules skipped")
        return result

    def rate(cases: dict[str, Any]) -> float:
        return sum(1 for i in common if cases[i]["passed"]) / len(common)

    def mean_cost(cases: dict[str, Any]) -> float:
        return sum(cases[i]["cost_usd"] for i in common) / len(common)

    def p95(cases: dict[str, Any]) -> float:
        return percentile([cases[i]["latency_ms"] for i in common], 95)

    b_rate, c_rate = rate(base_cases), rate(cur_cases)
    b_cost, c_cost = mean_cost(base_cases), mean_cost(cur_cases)
    b_p95, c_p95 = p95(base_cases), p95(cur_cases)
    result.rows = [
        ("pass rate", b_rate, c_rate),
        ("p95 latency ms", b_p95, c_p95),
        ("cost per case USD", b_cost, c_cost),
    ]

    if b_rate - c_rate > gate.max_pass_rate_drop + 1e-12:
        v.append(Violation("pass_rate_drop", f"pass rate fell {b_rate:.2%} to {c_rate:.2%} (max drop {gate.max_pass_rate_drop:.2%})"))

    inc = _pct_increase(b_cost, c_cost)
    if inc is None:
        if c_cost > 0:
            result.notes.append("baseline cost was zero: cost increase not evaluated")
    elif inc > gate.max_cost_increase_pct:
        v.append(Violation("cost_increase", f"cost per case up {inc:.1f}% (max {gate.max_cost_increase_pct:.1f}%)"))

    inc = _pct_increase(b_p95, c_p95)
    if inc is not None and inc > gate.max_p95_latency_increase_pct:
        v.append(Violation("latency_p95_increase", f"p95 latency up {inc:.1f}% (max {gate.max_p95_latency_increase_pct:.1f}%)"))

    if len(common) < 30:
        result.notes.append(f"only {len(common)} common cases: treat small differences as noise and read the flipped cases")
    return result
