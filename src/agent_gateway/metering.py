"""Per-agent cost metering and budget accounting (in memory)."""

from __future__ import annotations

import threading
from collections import defaultdict
from datetime import datetime, timezone

from pydantic import BaseModel, Field

from .config import ModelPrice


class Usage(BaseModel):
    """Model usage reported by the agent for the step that led to a tool call."""

    model: str
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)


class UnknownModelError(ValueError):
    pass


def period_key(now: float) -> str:
    return datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m")


class CostMeter:
    def __init__(self, prices: dict[str, ModelPrice]) -> None:
        self._prices = prices
        self._lock = threading.Lock()
        self._spend: dict[tuple[str, str], float] = defaultdict(float)
        self._counts: dict[str, dict[str, int]] = defaultdict(
            lambda: {"executed": 0, "denied": 0, "pending_approval": 0}
        )

    def usage_cost(self, usage: Usage | None) -> float:
        if usage is None:
            return 0.0
        price = self._prices.get(usage.model)
        if price is None:
            raise UnknownModelError(f"unknown model '{usage.model}'")
        return (
            usage.input_tokens / 1000 * price.input_per_1k_usd
            + usage.output_tokens / 1000 * price.output_per_1k_usd
        )

    def spent(self, agent_id: str, now: float) -> float:
        with self._lock:
            return self._spend[(agent_id, period_key(now))]

    def record(self, agent_id: str, amount_usd: float, now: float) -> None:
        with self._lock:
            self._spend[(agent_id, period_key(now))] += amount_usd

    def note(self, agent_id: str, outcome: str) -> None:
        with self._lock:
            self._counts[agent_id][outcome] += 1

    def report(self, agent_id: str, now: float) -> dict:
        with self._lock:
            counts = dict(self._counts[agent_id])
            spent = self._spend[(agent_id, period_key(now))]
        executed = counts.get("executed", 0)
        return {
            "period": period_key(now),
            "spent_usd": round(spent, 6),
            **counts,
            "cost_per_executed_call_usd": round(spent / executed, 6) if executed else None,
        }
