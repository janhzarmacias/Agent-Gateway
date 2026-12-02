"""Human identity: OIDC-style JWT verification and role-based access.

Approvers, operators and auditors authenticate with a signed JWT from an
identity provider. The gateway verifies signature, issuer, audience and
expiry, and reads identity and roles from claims, so an approver's name is
proven rather than asserted (see adr/0014).

Only asymmetric algorithms are accepted, which rules out `none` and
HMAC-with-public-key confusion attacks.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jwt

ASYMMETRIC_ALGORITHMS = {"RS256", "RS384", "RS512", "ES256", "ES384", "ES512", "PS256", "PS384", "PS512"}

# Role -> what it may do. "admin" implies everything.
APPROVER = "approver"
OPERATOR = "operator"
AUDITOR = "auditor"
ADMIN = "admin"


class AuthError(Exception):
    """Credential missing, malformed or invalid."""


@dataclass(frozen=True)
class Principal:
    id: str
    roles: frozenset[str]
    verified: bool  # True only for identities proven by a verified token

    def has_any(self, allowed: set[str]) -> bool:
        return ADMIN in self.roles or bool(self.roles & allowed)


class OidcVerifier:
    def __init__(
        self,
        *,
        issuer: str,
        audience: str,
        public_key_pem: str | None = None,
        jwks: dict[str, Any] | None = None,
        algorithms: tuple[str, ...] = ("RS256",),
        roles_claim: str = "roles",
        id_claim: str = "sub",
        leeway_seconds: int = 30,
    ) -> None:
        if not (public_key_pem or jwks):
            raise ValueError("provide a public key or a JWKS")
        bad = set(algorithms) - ASYMMETRIC_ALGORITHMS
        if bad:
            raise ValueError(f"only asymmetric algorithms are allowed, not {sorted(bad)}")
        self._issuer = issuer
        self._audience = audience
        self._pem = public_key_pem
        self._jwks = jwt.PyJWKSet.from_dict(jwks) if jwks else None
        self._algorithms = list(algorithms)
        self._roles_claim = roles_claim
        self._id_claim = id_claim
        self._leeway = leeway_seconds

    @classmethod
    def from_files(
        cls,
        *,
        issuer: str,
        audience: str,
        public_key_file: str | None = None,
        jwks_file: str | None = None,
        **kwargs: Any,
    ) -> "OidcVerifier":
        pem = Path(public_key_file).read_text() if public_key_file else None
        jwks = json.loads(Path(jwks_file).read_text()) if jwks_file else None
        return cls(issuer=issuer, audience=audience, public_key_pem=pem, jwks=jwks, **kwargs)

    def _key_for(self, token: str) -> Any:
        if self._pem:
            return self._pem
        header = jwt.get_unverified_header(token)
        kid = header.get("kid")
        assert self._jwks is not None
        for key in self._jwks.keys:
            if kid is None or key.key_id == kid:
                return key.key
        raise AuthError("unknown signing key")

    def verify(self, token: str) -> Principal:
        try:
            claims = jwt.decode(
                token,
                self._key_for(token),
                algorithms=self._algorithms,
                audience=self._audience,
                issuer=self._issuer,
                leeway=self._leeway,
                options={"require": ["exp", "iss", "aud", self._id_claim]},
            )
        except AuthError:
            raise
        except jwt.PyJWTError as exc:
            raise AuthError(type(exc).__name__) from exc

        raw_roles = claims.get(self._roles_claim, [])
        roles = frozenset([raw_roles] if isinstance(raw_roles, str) else raw_roles)
        return Principal(id=str(claims[self._id_claim]), roles=roles, verified=True)
