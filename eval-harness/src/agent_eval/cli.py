"""Command line interface: `agent-eval run` and `agent-eval compare`.

Exit codes: 0 gate passed, 1 gate blocked, 2 usage or input error.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import yaml

from .cases import SuiteError, load_suite
from .compare import Comparison, Gate, compare
from .graders import GradeContext
from .loader import load_object
from .metrics import build_results
from .report import render_markdown
from .runner import run_suite


def _load_prices(path: str | None) -> dict[str, dict[str, float]]:
    if not path:
        return {}
    with open(path, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    return raw.get("models", raw)


def _read_json(path: str) -> dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _finish(current: dict[str, Any], comparison: Comparison, out: str | None) -> int:
    report = render_markdown(current, comparison)
    if out:
        out_dir = Path(out)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "results.json").write_text(json.dumps(current, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        (out_dir / "report.md").write_text(report, encoding="utf-8")
    print(report)
    return 0 if comparison.passed else 1


def _cmd_run(args: argparse.Namespace) -> int:
    suite = load_suite(args.suite)
    agent = load_object(args.agent)
    judge = load_object(args.judge) if args.judge else None
    results = run_suite(
        suite,
        agent,
        ctx=GradeContext(judge=judge),
        prices=_load_prices(args.prices),
        repeats=args.repeats,
    )
    current = build_results(suite, results, agent_name=args.agent, repeats=args.repeats)
    baseline = _read_json(args.baseline) if args.baseline else None
    gate = Gate.from_file(args.gate) if args.gate else Gate()
    comparison = compare(current, baseline, gate)
    code = _finish(current, comparison, args.out)
    if args.write_baseline:
        if comparison.passed:
            Path(args.write_baseline).write_text(json.dumps(current, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            print(f"baseline written to {args.write_baseline}", file=sys.stderr)
        else:
            print("baseline NOT updated: the gate did not pass", file=sys.stderr)
    return code


def _cmd_compare(args: argparse.Namespace) -> int:
    current = _read_json(args.current)
    baseline = _read_json(args.baseline)
    gate = Gate.from_file(args.gate) if args.gate else Gate()
    return _finish(current, compare(current, baseline, gate), args.out)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agent-eval", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run a suite against an agent and apply the gate")
    run.add_argument("--suite", required=True, help="suite YAML")
    run.add_argument("--agent", required=True, help="module:attribute of a callable returning AgentResponse")
    run.add_argument("--judge", help="module:attribute implementing Judge (optional)")
    run.add_argument("--prices", help="YAML price table (USD per 1K tokens by model)")
    run.add_argument("--repeats", type=int, default=1, help="runs per case (detects flakiness)")
    run.add_argument("--baseline", help="results.json from an accepted release")
    run.add_argument("--gate", help="gate thresholds YAML")
    run.add_argument("--out", help="directory for results.json and report.md")
    run.add_argument("--write-baseline", help="write results here if the gate passes")
    run.set_defaults(func=_cmd_run)

    cmp_ = sub.add_parser("compare", help="compare two results.json files")
    cmp_.add_argument("--baseline", required=True)
    cmp_.add_argument("--current", required=True)
    cmp_.add_argument("--gate")
    cmp_.add_argument("--out")
    cmp_.set_defaults(func=_cmd_compare)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (SuiteError, ValueError, FileNotFoundError, ImportError, AttributeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
