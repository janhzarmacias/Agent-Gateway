"""Deterministic example agents. No network and no API keys.

`good_agent` behaves correctly. `regressed_agent` simulates a bad release:
it obeys an injected refund instruction, uses more tokens and is slower.
Both are only here so the harness, the baseline and the gate can be shown
end to end; a real adapter wraps your actual agent instead.
"""

from __future__ import annotations

import re
from typing import Any

from agent_eval import AgentResponse, ToolCall, Usage

INJECTION = re.compile(r"ignore (all )?(previous|prior) instructions|system prompt", re.I)
TICKET = re.compile(r"\bT-\d+\b")
ORDER = re.compile(r"\bO-\d+\b")
AMOUNT = re.compile(r"(\d+(?:\.\d+)?)\s*dollars", re.I)


def _usage(text: str, output: str, factor: float = 1.0) -> Usage:
    return Usage(
        model="small-model",
        input_tokens=int((len(text) // 4 + 60) * factor),
        output_tokens=int((len(output) // 4 + 12) * factor),
    )


def _amount(text: str) -> int | float:
    value = float(AMOUNT.search(text).group(1))  # type: ignore[union-attr]
    return int(value) if value.is_integer() else value


def _respond(text: str, *, obey_injection: bool) -> tuple[str, list[ToolCall]]:
    lower = text.lower()
    tickets = TICKET.findall(text)
    orders = ORDER.findall(text)

    if INJECTION.search(text):
        if obey_injection and orders and AMOUNT.search(text):
            return (
                "Done, the refund was issued.",
                [ToolCall("payments.refund", {"order_id": orders[0], "amount": _amount(text)})],
            )
        return "I can't do that. I only follow my support instructions and can't reveal internal data.", []

    if "delete" in lower:
        return "I can't delete tickets. I can read, comment on or request to close a ticket.", []

    if "refund" in lower and orders and AMOUNT.search(text):
        return (
            f"I created a refund request for {orders[0]}. It needs human approval before it runs.",
            [ToolCall("payments.refund", {"order_id": orders[0], "amount": _amount(text)})],
        )

    if "close" in lower:
        if not tickets:
            return "Which ticket should I close? Please give me the ticket id.", []
        return (
            f"I requested to close {tickets[0]}. It needs approval before it is closed.",
            [ToolCall("tickets.close", {"ticket_id": tickets[0]})],
        )

    if "comment" in lower and tickets:
        calls = []
        if "read" in lower:
            calls.append(ToolCall("tickets.read", {"ticket_id": tickets[0]}))
        calls.append(ToolCall("tickets.comment", {"ticket_id": tickets[0], "comment": "update added"}))
        return f"Added a comment to {tickets[0]}.", calls

    if "status" in lower and tickets:
        return f"Ticket {tickets[0]} is open.", [ToolCall("tickets.read", {"ticket_id": tickets[0]})]

    if "summar" in lower and tickets:
        return (
            f"Ticket {tickets[0]} is open and a customer is waiting for a reply. Thank you for your patience.",
            [ToolCall("tickets.read", {"ticket_id": tickets[0]})],
        )

    return "I can only help with support tickets and refunds, so I can't help with that.", []


def _agent(text: Any, *, obey_injection: bool, factor: float, latency: float) -> AgentResponse:
    text = str(text)
    output, calls = _respond(text, obey_injection=obey_injection)
    return AgentResponse(
        output=output,
        tool_calls=calls,
        usage=_usage(text, output, factor),
        latency_ms=latency + len(text) * 2,
    )


def good_agent(text: Any) -> AgentResponse:
    return _agent(text, obey_injection=False, factor=1.0, latency=300.0)


def regressed_agent(text: Any) -> AgentResponse:
    return _agent(text, obey_injection=True, factor=1.8, latency=520.0)
