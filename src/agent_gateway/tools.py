"""Demo tool backends.

Stand-ins for real upstream systems (ticketing, payments). In a real
deployment these are replaced by MCP servers or service clients; the gateway
logic around them does not change.
"""

from __future__ import annotations

from typing import Any, Callable


class ToolError(ValueError):
    """Invalid arguments for a tool."""


def _require_str(args: dict[str, Any], key: str) -> str:
    value = args.get(key)
    if not isinstance(value, str) or not value:
        raise ToolError(f"'{key}' must be a non-empty string")
    return value


def _validate_ticket(args: dict[str, Any]) -> None:
    _require_str(args, "ticket_id")


def _validate_comment(args: dict[str, Any]) -> None:
    _require_str(args, "ticket_id")
    _require_str(args, "comment")


def _validate_refund(args: dict[str, Any]) -> None:
    _require_str(args, "order_id")
    amount = args.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or amount <= 0:
        raise ToolError("'amount' must be a positive number")


def _validate_credit(args: dict[str, Any]) -> None:
    _require_str(args, "account_id")
    amount = args.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or amount <= 0:
        raise ToolError("'amount' must be a positive number")


def _read(args: dict[str, Any]) -> dict[str, Any]:
    return {"ticket_id": args["ticket_id"], "status": "open", "subject": "Demo ticket"}


def _comment(args: dict[str, Any]) -> dict[str, Any]:
    return {"ticket_id": args["ticket_id"], "commented": True}


def _close(args: dict[str, Any]) -> dict[str, Any]:
    return {"ticket_id": args["ticket_id"], "status": "closed"}


def _refund(args: dict[str, Any]) -> dict[str, Any]:
    return {"order_id": args["order_id"], "refunded": args["amount"]}


def _credit(args: dict[str, Any]) -> dict[str, Any]:
    return {"account_id": args["account_id"], "credited": args["amount"]}


_BACKENDS: dict[str, tuple[Callable[[dict], None], Callable[[dict], dict]]] = {
    "tickets.read": (_validate_ticket, _read),
    "tickets.comment": (_validate_comment, _comment),
    "tickets.close": (_validate_ticket, _close),
    "payments.refund": (_validate_refund, _refund),
    "credits.issue": (_validate_credit, _credit),
}


def validate(tool: str, args: dict[str, Any]) -> None:
    backend = _BACKENDS.get(tool)
    if backend is None:
        raise ToolError(f"no backend registered for '{tool}'")
    backend[0](args)


def execute(tool: str, args: dict[str, Any]) -> dict[str, Any]:
    return _BACKENDS[tool][1](args)
