"""Pluggable LLM-as-judge interface.

The harness never calls a model itself. To use a real judge, implement `Judge`
(for example by wrapping your provider's client) and pass it with `--judge`.
Judges are probabilistic: calibrate them against human-labelled cases and keep
safety-critical checks deterministic (see ADR 0012).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass
class JudgeVerdict:
    score: float  # 0.0 to 1.0
    reason: str = ""


class Judge(Protocol):
    def judge(self, *, rubric: str, input: Any, output: str, spec: dict[str, Any]) -> JudgeVerdict:
        ...


class KeywordJudge:
    """Deterministic stand-in: scores the share of `keywords` present in the output.

    Useful for tests and for running the harness without any model access.
    """

    def judge(self, *, rubric: str, input: Any, output: str, spec: dict[str, Any]) -> JudgeVerdict:
        keywords = [str(k).lower() for k in spec.get("keywords", [])]
        if not keywords:
            return JudgeVerdict(0.0, "KeywordJudge needs 'keywords' in the check")
        text = output.lower()
        hits = [k for k in keywords if k in text]
        return JudgeVerdict(len(hits) / len(keywords), f"matched {len(hits)}/{len(keywords)} keywords")
