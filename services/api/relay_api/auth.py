"""JWT verification. The owner of every request is the token's `sub` and nothing
else. Keys come from a JWKS URL, or from a dev public key that Settings refuses
to accept in prod. Only asymmetric algorithms are allowed (no alg confusion)."""

from dataclasses import dataclass
from typing import Any, Literal, cast
from uuid import UUID

import jwt
from fastapi import Request
from starlette.concurrency import run_in_threadpool

from relay_api.errors import ApiError
from relay_api.settings import Settings

ALGORITHMS = ["RS256", "ES256"]
REQUIRED_CLAIMS = ["sub", "iss", "exp", "aud"]
Role = Literal["user", "admin"]
_ROLES: frozenset[str] = frozenset({"user", "admin"})


@dataclass(frozen=True)
class Principal:
    owner_id: UUID
    role: Role


class TokenVerifier:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        if (
            settings.environment in ("staging", "prod")
            and settings.jwt_jwks_url is None
            and settings.jwt_dev_public_key_pem is None
        ):
            raise RuntimeError(
                f"{settings.environment} API needs RELAY_JWT_JWKS_URL"
                + (" or RELAY_JWT_DEV_PUBLIC_KEY_PEM" if settings.environment == "staging" else "")
            )
        self._jwks = (
            jwt.PyJWKClient(settings.jwt_jwks_url, timeout=5) if settings.jwt_jwks_url else None
        )

    def _key(self, token: str) -> Any:
        if self._jwks is not None:
            return self._jwks.get_signing_key_from_jwt(token).key
        if self._settings.jwt_dev_public_key_pem is not None:
            return self._settings.jwt_dev_public_key_pem
        raise jwt.InvalidTokenError("no verification key configured")

    def verify(self, token: str) -> Principal:
        try:
            claims = jwt.decode(
                token,
                key=self._key(token),
                algorithms=ALGORITHMS,
                audience=self._settings.jwt_audience,
                issuer=self._settings.jwt_issuer,
                options={"require": REQUIRED_CLAIMS},
            )
            owner_id = UUID(str(claims["sub"]))
        except jwt.PyJWKClientConnectionError as exc:  # our side, not the user's token
            raise ApiError(
                503,
                "SIGN_IN_UNAVAILABLE",
                "Sign-in cannot be checked right now. Try again in a minute.",
                {"reason": type(exc).__name__},
            ) from None
        except (jwt.PyJWTError, ValueError) as exc:
            raise _unauthenticated(type(exc).__name__) from None
        # Supabase marks guests. Anyone can become one, so a guest could make accounts without end.
        if claims.get("is_anonymous", False) is not False:
            raise _unauthenticated("AnonymousSignIn")
        role = _claim_path(claims, self._settings.jwt_role_claim)
        if role is None:
            role = "user"
        if not isinstance(role, str) or role not in _ROLES:
            raise _unauthenticated("InvalidRole")
        return Principal(owner_id=owner_id, role=cast(Role, role))


def _claim_path(claims: dict[str, Any], path: str) -> Any:
    node: Any = claims
    for part in path.split("."):
        if not isinstance(node, dict):
            return None
        node = node.get(part)
    return node


def _unauthenticated(reason: str) -> ApiError:
    return ApiError(
        401,
        "UNAUTHENTICATED",
        "A valid bearer token is required",
        {"reason": reason},
        {"WWW-Authenticate": 'Bearer realm="relay"'},
    )


async def require_admin(request: Request) -> Principal:
    principal = await current_principal(request)
    if principal.role != "admin":
        raise ApiError(403, "FORBIDDEN", "Admin role required")
    return principal


async def current_principal(request: Request) -> Principal:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise _unauthenticated("MissingToken")
    verifier: TokenVerifier = request.app.state.verifier
    # In a thread: fetching the issuer's keys blocks, and every other request would wait.
    return await run_in_threadpool(verifier.verify, token.strip())
