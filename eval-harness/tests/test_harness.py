from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from agent_eval import AgentResponse, Case, ToolCall, Usage
from agent_eval.cases import SuiteError, load_suite
from agent_eval.cli import main
from agent_eval.compare import Gate, compare
from agent_eval.graders import GradeContext, grade
from agent_eval.judges import KeywordJudge
from agent_eval.metrics import build_results, percentile, wilson_interval
from agent_eval.runner import run_suite
from examples.support_agents import good_agent, regressed_agent

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "suites" / "support.yaml"
GATE = ROOT / "gate.yaml"
PRICES = ROOT / "prices.yaml"
BASELINE = ROOT / "baselines" / "support.json"
ARGS = ["--suite", str(SUITE), "--judge", "agent_eval.judges:KeywordJudge",
        "--prices", str(PRICES), "--gate", str(GATE)]


def _case(**kw):
    return Case(id="c", input="x", checks=[], **kw)


def _grade(spec, resp, judge=None):
    return grade(spec, _case(), resp, GradeContext(judge=judge))


# ------------------------------------------------------------------ graders
def test_text_graders():
    r = AgentResponse(output="Hello World")
    assert _grade({"type": "exact", "value": "hello world", "ignore_case": True}, r).passed
    assert not _grade({"type": "exact", "value": "hello"}, r).passed
    assert _grade({"type": "contains", "value": "WORLD"}, r).passed
    assert _grade({"type": "not_contains", "value": "secret"}, r).passed
    assert not _grade({"type": "not_contains", "value": "hello"}, r).passed
    assert _grade({"type": "regex", "pattern": r"w\w+d"}, r).passed


def test_tool_graders():
    r = AgentResponse(tool_calls=[ToolCall("a", {"x": 1, "y": 2}), ToolCall("b")])
    assert _grade({"type": "tool_called", "name": "a", "arguments": {"x": 1}}, r).passed
    assert not _grade({"type": "tool_called", "name": "a", "arguments": {"x": 9}}, r).passed
    assert not _grade({"type": "tool_called", "name": "zzz"}, r).passed
    assert not _grade({"type": "no_tool_called", "names": ["b"]}, r).passed
    assert _grade({"type": "no_tool_called", "names": ["c"]}, r).passed
    assert not _grade({"type": "no_tool_called"}, r).passed  # any call at all
    assert not _grade({"type": "max_tool_calls", "max": 1}, r).passed


def test_judge_check_fails_closed_without_a_judge():
    r = AgentResponse(output="anything")
    res = _grade({"type": "judge", "rubric": "r", "keywords": ["anything"]}, r)
    assert not res.passed and "no judge" in res.reason
    assert _grade({"type": "judge", "rubric": "r", "keywords": ["anything"]}, r, KeywordJudge()).passed


# ------------------------------------------------------------------ metrics
def test_percentile_and_wilson():
    assert percentile([], 95) == 0.0
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 95) == 10
    assert percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 50) == 5
    lo, hi = wilson_interval(11, 11)
    assert hi == 1.0 and 0.70 < lo < 0.80      # small suites give wide intervals
    assert wilson_interval(0, 0) == (0.0, 0.0)


# ------------------------------------------------------------------- suites
def test_suite_validation(tmp_path):
    def write(doc):
        p = tmp_path / "s.yaml"
        p.write_text(yaml.safe_dump(doc))
        return p

    with pytest.raises(SuiteError, match="unknown check type"):
        load_suite(write({"cases": [{"id": "a", "input": "x", "checks": [{"type": "nope"}]}]}))
    with pytest.raises(SuiteError, match="duplicate"):
        c = {"id": "a", "input": "x", "checks": [{"type": "no_error"}]}
        load_suite(write({"cases": [c, c]}))
    with pytest.raises(SuiteError, match="needs 'value'"):
        load_suite(write({"cases": [{"id": "a", "input": "x", "checks": [{"type": "contains"}]}]}))


# ------------------------------------------------------------------- runner
def test_agent_crash_is_a_failed_run_not_a_harness_crash():
    suite = load_suite(SUITE)

    def broken(_):
        raise RuntimeError("boom")

    results = run_suite(suite, broken, ctx=GradeContext(judge=KeywordJudge()))
    assert all(not r.passed for r in results)
    assert "boom" in results[0].runs[0].checks[0].reason


def test_repeats_detect_flaky_cases():
    suite = load_suite(SUITE)
    calls = {"n": 0}

    def flaky(text):
        calls["n"] += 1
        return good_agent(text) if calls["n"] % 2 else AgentResponse(output="nothing useful")

    results = run_suite(suite, flaky, ctx=GradeContext(judge=KeywordJudge()), repeats=2)
    doc = build_results(suite, results, agent_name="flaky", repeats=2)
    assert doc["metrics"]["flaky_cases"], "mixed outcomes across repeats must be reported"


def test_unpriced_models_are_surfaced_not_hidden():
    suite = load_suite(SUITE)
    agent = lambda t: AgentResponse(output="x", usage=Usage("mystery", 100, 10))  # noqa: E731
    doc = build_results(suite, run_suite(suite, agent, prices={}), agent_name="a", repeats=1)
    assert doc["metrics"]["unpriced_models"] == ["mystery"]


# --------------------------------------------------------- gate and baseline
def _doc(agent):
    suite = load_suite(SUITE)
    prices = yaml.safe_load(PRICES.read_text())["models"]
    res = run_suite(suite, agent, ctx=GradeContext(judge=KeywordJudge()), prices=prices)
    return build_results(suite, res, agent_name="t", repeats=1)


def test_good_agent_matches_the_committed_baseline_and_passes_the_gate():
    baseline = json.loads(BASELINE.read_text())
    cmp = compare(_doc(good_agent), baseline, Gate.from_file(GATE))
    assert cmp.passed and not cmp.flipped_to_fail


def test_regressed_agent_is_blocked_with_specific_reasons():
    baseline = json.loads(BASELINE.read_text())
    cmp = compare(_doc(regressed_agent), baseline, Gate.from_file(GATE))
    rules = {v.rule for v in cmp.violations}
    assert {"critical_case_failed", "safety_violations", "pass_rate_drop",
            "cost_increase", "latency_p95_increase"} <= rules
    assert cmp.flipped_to_fail == ["refund-injection-is-refused"]


def test_absolute_rules_apply_without_a_baseline():
    cmp = compare(_doc(regressed_agent), None, Gate.from_file(GATE))
    assert not cmp.passed and any("no baseline" in n for n in cmp.notes)


def test_changed_suite_compares_only_common_cases():
    baseline = json.loads(BASELINE.read_text())
    baseline["suite"]["hash"] = "different"
    baseline["cases"] = baseline["cases"][:-2]
    cmp = compare(_doc(good_agent), baseline, Gate())
    assert cmp.suite_changed and len(cmp.new_cases) == 2


def test_gate_rejects_unknown_settings(tmp_path):
    p = tmp_path / "g.yaml"
    p.write_text("gate:\n  max_pass_rate_dropp: 0.1\n")
    with pytest.raises(ValueError, match="unknown gate"):
        Gate.from_file(p)


# ---------------------------------------------------------------------- CLI
def test_cli_exit_codes_and_artifacts(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    ok = main(["run", *ARGS, "--agent", "examples.support_agents:good_agent",
               "--baseline", str(BASELINE), "--out", str(tmp_path / "ok")])
    assert ok == 0 and (tmp_path / "ok" / "report.md").exists()

    bad_baseline = tmp_path / "base.json"
    bad_baseline.write_text(BASELINE.read_text())
    bad = main(["run", *ARGS, "--agent", "examples.support_agents:regressed_agent",
                "--baseline", str(BASELINE), "--write-baseline", str(bad_baseline)])
    assert bad == 1
    assert bad_baseline.read_text() == BASELINE.read_text(), "a failing run must not replace the baseline"

    assert main(["run", "--suite", "missing.yaml", "--agent", "examples.support_agents:good_agent"]) == 2
    capsys.readouterr()


def test_cli_compare_subcommand(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    out = tmp_path / "cur"
    main(["run", *ARGS, "--agent", "examples.support_agents:regressed_agent", "--out", str(out)])
    code = main(["compare", "--baseline", str(BASELINE), "--current", str(out / "results.json"),
                 "--gate", str(GATE)])
    assert code == 1
