"""Per-agent cost metering and budget accounting (durable)."""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field

from .config import ModelPrice
from .db import Database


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
    def __init__(self, prices: dict[str, ModelPrice], db: Database) -> None:
        self._prices = prices
        self._db = db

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
        return self._db.get_spend(agent_id, period_key(now))

    def record(self, agent_id: str, amount_usd: float, now: float) -> None:
        self._db.add_spend(agent_id, period_key(now), amount_usd)

    def record_executed(self, agent_id: str, amount_usd: float, now: float) -> None:
        """Spend plus the `executed` counter, atomically and with a single commit."""
        self._db.record_outcome(agent_id, period_key(now), amount_usd, "executed")

    def note(self, agent_id: str, outcome: str) -> None:
        self._db.incr(agent_id, outcome)

    def spend_by_agent(self, now: float) -> dict[str, float]:
        return self._db.spend_for_period(period_key(now))

    def all_counts(self) -> dict[str, dict[str, int]]:
        return self._db.counts()

    def report(self, agent_id: str, now: float) -> dict:
        counts = self._db.counts(agent_id).get(agent_id, {})
        spent = self.spent(agent_id, now)
        executed = counts.get("executed", 0)
        return {
            "period": period_key(now),
            "spent_usd": round(spent, 6),
            **counts,
            "cost_per_executed_call_usd": round(spent / executed, 6) if executed else None,
        }
