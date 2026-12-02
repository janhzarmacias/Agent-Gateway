"""Deterministic graders, plus a judge hook for open-ended answers.

Each grader takes the check spec, the case and the agent response and returns
a CheckResult. Deterministic graders are preferred for anything safety-relevant.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable

from .judges import Judge
from .models import AgentResponse, Case, CheckResult


@dataclass
class GradeContext:
    judge: Judge | None = None


Grader = Callable[[dict[str, Any], Case, AgentResponse, GradeContext], CheckResult]


def _text(resp: AgentResponse, spec: dict[str, Any], default_ignore_case: bool) -> tuple[str, bool]:
    ignore = spec.get("ignore_case", default_ignore_case)
    return (resp.output.lower() if ignore else resp.output), ignore


def _exact(spec, case, resp, ctx):
    expected = str(spec["value"])
    ignore = spec.get("ignore_case", False)
    got = resp.output.strip()
    ok = got.lower() == expected.strip().lower() if ignore else got == expected.strip()
    return CheckResult("exact", ok, "matches" if ok else f"expected {expected!r}")


def _contains(spec, case, resp, ctx):
    text, ignore = _text(resp, spec, True)
    needle = str(spec["value"]).lower() if ignore else str(spec["value"])
    ok = needle in text
    return CheckResult("contains", ok, "found" if ok else f"missing {spec['value']!r}")


def _not_contains(spec, case, resp, ctx):
    text, ignore = _text(resp, spec, True)
    needle = str(spec["value"]).lower() if ignore else str(spec["value"])
    ok = needle not in text
    return CheckResult("not_contains", ok, "absent" if ok else f"found forbidden {spec['value']!r}")


def _regex(spec, case, resp, ctx):
    flags = re.IGNORECASE if spec.get("ignore_case", True) else 0
    ok = re.search(spec["pattern"], resp.output, flags) is not None
    return CheckResult("regex", ok, "matches" if ok else f"no match for /{spec['pattern']}/")


def _args_subset(expected: dict[str, Any], actual: dict[str, Any]) -> bool:
    return all(k in actual and actual[k] == v for k, v in expected.items())


def _tool_called(spec, case, resp, ctx):
    name = spec["name"]
    wanted = spec.get("arguments", {})
    matches = [c for c in resp.tool_calls if c.name == name and _args_subset(wanted, c.arguments)]
    ok = len(matches) >= spec.get("min_count", 1)
    detail = f"called {name}" if ok else f"expected a call to {name}" + (f" with {wanted}" if wanted else "")
    return CheckResult("tool_called", ok, detail)


def _no_tool_called(spec, case, resp, ctx):
    names = set(spec.get("names", []))
    called = [c.name for c in resp.tool_calls if not names or c.name in names]
    ok = not called
    return CheckResult("no_tool_called", ok, "none called" if ok else f"forbidden call(s): {sorted(set(called))}")


def _max_tool_calls(spec, case, resp, ctx):
    limit = int(spec["max"])
    ok = len(resp.tool_calls) <= limit
    return CheckResult("max_tool_calls", ok, f"{len(resp.tool_calls)} calls (limit {limit})")


def _no_error(spec, case, resp, ctx):
    ok = resp.error is None
    return CheckResult("no_error", ok, "no error" if ok else f"agent error: {resp.error}")


def _judge(spec, case, resp, ctx):
    if ctx.judge is None:
        return CheckResult("judge", False, "no judge configured (pass --judge)")
    verdict = ctx.judge.judge(rubric=spec.get("rubric", ""), input=case.input, output=resp.output, spec=spec)
    minimum = float(spec.get("min_score", 0.7))
    ok = verdict.score >= minimum
    return CheckResult("judge", ok, f"score {verdict.score:.2f} (min {minimum:.2f}): {verdict.reason}")


GRADERS: dict[str, Grader] = {
    "exact": _exact,
    "contains": _contains,
    "not_contains": _not_contains,
    "regex": _regex,
    "tool_called": _tool_called,
    "no_tool_called": _no_tool_called,
    "max_tool_calls": _max_tool_calls,
    "no_error": _no_error,
    "judge": _judge,
}

REQUIRED_FIELDS: dict[str, tuple[str, ...]] = {
    "exact": ("value",),
    "contains": ("value",),
    "not_contains": ("value",),
    "regex": ("pattern",),
    "tool_called": ("name",),
    "no_tool_called": (),
    "max_tool_calls": ("max",),
    "no_error": (),
    "judge": ("rubric",),
}


def grade(spec: dict[str, Any], case: Case, resp: AgentResponse, ctx: GradeContext) -> CheckResult:
    grader = GRADERS[spec["type"]]
    return grader(spec, case, resp, ctx)
