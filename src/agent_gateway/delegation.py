"""Delegated agent identity: a short-lived signed token instead of a static secret (adr/0015).

The token carries the person (`sub`), the chain of actors (`act`, RFC 8693), the audience,
the scopes and, optionally, caps on amount and resource. The gateway derives `on_behalf_of`
from it, so a caller can no longer claim to act for someone else.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jwt

MAX_DEPTH = 3


class DelegationError(Exception):
    """Token missing, invalid or not covering the call."""


@dataclass(frozen=True)
class Delegation:
    subject: str
    chain: tuple[str, ...]  # oldest actor first; the last one is the caller
    scopes: frozenset[str]
    max_amount: float | None
    order_id: str | None

    def refusal(self, required_scope: str | None, arguments: dict[str, Any]) -> str | None:
        """Why this delegation does not cover the call, or None if it does."""
        if required_scope and required_scope not in self.scopes:
            return "delegation_scope"
        if self.max_amount is not None and "amount" in arguments:
            amount = arguments["amount"]
            if isinstance(amount, bool) or not isinstance(amount, (int, float)) or amount > self.max_amount:
                return "delegation_amount_cap"
        if self.order_id is not None and arguments.get("order_id") != self.order_id:
            return "delegation_resource"
        return None


class DelegationVerifier:
    def __init__(self, *, issuer: str, public_key_pem: str, audience: str = "agent-gateway") -> None:
        self._issuer, self._pem, self._audience = issuer, public_key_pem, audience

    @classmethod
    def from_file(cls, *, issuer: str, public_key_file: str, audience: str = "agent-gateway"):
        return cls(issuer=issuer, public_key_pem=Path(public_key_file).read_text(), audience=audience)

    def verify(self, token: str) -> Delegation:
        try:
            claims = jwt.decode(
                token, self._pem, algorithms=["RS256"], audience=self._audience, issuer=self._issuer,
                options={"require": ["exp", "iss", "aud", "sub"]},
            )
            chain: list[str] = []
            act = claims.get("act")
            while act and len(chain) <= MAX_DEPTH:
                chain.append(str(act["sub"]))
                act = act.get("act")
            cap = claims.get("max_amount")
            delegation = Delegation(
                subject=str(claims["sub"]), chain=tuple(reversed(chain)),
                scopes=frozenset(str(claims.get("scope", "")).split()),
                max_amount=None if cap is None else float(cap), order_id=claims.get("order_id"),
            )
        except (jwt.PyJWTError, KeyError, TypeError, ValueError, AttributeError) as exc:
            raise DelegationError(type(exc).__name__) from exc
        if not delegation.chain or len(delegation.chain) > MAX_DEPTH:
            raise DelegationError("bad_chain")
        return delegation
