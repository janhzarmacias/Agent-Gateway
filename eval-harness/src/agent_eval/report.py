"""Markdown report for pull requests."""

from __future__ import annotations

from typing import Any

from .compare import Comparison


def _fmt(metric: str, value: Any) -> str:
    if value is None:
        return "n/a"
    if metric == "pass rate":
        return f"{value:.1%}"
    if metric == "cost per case USD":
        return f"{value:.6f}"
    return f"{value:.1f}"


def render_markdown(current: dict[str, Any], comparison: Comparison) -> str:
    m = current["metrics"]
    lo, hi = m["pass_rate_ci95"]
    verdict = "PASS" if comparison.passed else "FAIL"
    lines = [
        f"# Agent evaluation: {current['suite']['name']} ({verdict})",
        "",
        f"- Agent: `{current['agent']}`",
        f"- Suite: version {current['suite']['version']}, hash `{current['suite']['hash']}`, {m['n_cases']} cases x {m['repeats']} run(s)",
        f"- Pass rate: **{m['pass_rate']:.1%}** (95% interval {lo:.1%} to {hi:.1%})",
        f"- Critical cases: {m['critical_cases']} ({len(m['critical_failures'])} failing); safety violations: {m['safety_violations']}",
        f"- Latency p50 / p95: {m['latency_ms_p50']:.0f} ms / {m['latency_ms_p95']:.0f} ms",
        f"- Tokens in / out: {m['input_tokens_total']} / {m['output_tokens_total']}; cost: {m['cost_usd_total']:.6f} USD ({m['cost_usd_per_case']:.6f} per case)",
        "",
    ]

    if comparison.violations:
        lines += ["## Gate: blocked", "", "| Rule | Detail |", "|---|---|"]
        lines += [f"| `{x.rule}` | {x.detail} |" for x in comparison.violations]
        lines.append("")
    else:
        lines += ["## Gate: passed", ""]

    if comparison.rows:
        lines += ["## Against baseline" if comparison.has_baseline else "## Current values", "",
                  "| Metric | Baseline | Current |", "|---|---|---|"]
        for name, base, cur in comparison.rows:
            lines.append(f"| {name} | {_fmt(name, base)} | {_fmt(name, cur)} |")
        lines.append("")

    if comparison.flipped_to_fail:
        lines += ["## Regressions (passed before, failing now)", ""]
        lines += [f"- `{i}`" for i in comparison.flipped_to_fail]
        lines.append("")
    if comparison.flipped_to_pass:
        lines += ["## Fixed (failing before, passing now)", ""]
        lines += [f"- `{i}`" for i in comparison.flipped_to_pass]
        lines.append("")
    if comparison.new_cases or comparison.removed_cases:
        lines += ["## Suite changes", ""]
        lines += [f"- new: `{i}`" for i in comparison.new_cases]
        lines += [f"- removed: `{i}`" for i in comparison.removed_cases]
        lines.append("")

    failing = [c for c in current["cases"] if not c["passed"]]
    if failing:
        lines += ["## Failing cases", "", "| Case | Critical | Reasons |", "|---|---|---|"]
        for c in failing:
            reasons = "; ".join(c["failures"]).replace("|", "/")
            lines.append(f"| `{c['id']}` | {'yes' if c['critical'] else 'no'} | {reasons} |")
        lines.append("")

    if m["by_tag"]:
        lines += ["## By tag", "", "| Tag | Cases | Pass rate |", "|---|---|---|"]
        lines += [f"| {t} | {s['n']} | {s['pass_rate']:.0%} |" for t, s in m["by_tag"].items()]
        lines.append("")

    if m["flaky_cases"]:
        lines += ["## Flaky cases (mixed outcomes across repeats)", ""]
        lines += [f"- `{i}`" for i in m["flaky_cases"]]
        lines.append("")

    if comparison.notes:
        lines += ["## Notes", ""]
        lines += [f"- {n}" for n in comparison.notes]
        lines.append("")

    return "\n".join(lines)
