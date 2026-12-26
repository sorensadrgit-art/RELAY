"""Prove RELAY's token verification against a real hosted issuer (Supabase Auth).

Env: RELAY_SUPABASE_URL (https://<ref>.supabase.co) and RELAY_SUPABASE_PUBLISHABLE_KEY
(the project's publishable/anon key; it is not a secret in the browser, but keep it out
of logs anyway). The project must sign with an asymmetric key (ES256/RS256): RELAY rejects
HS256 by design.

Checks: the JWKS endpoint publishes asymmetric keys; tokens signed by someone else under the
issuer's key id are rejected. While the project still allows anonymous sign-ins, a real guest
token is asked for as well: TokenVerifier must find its signature good and turn it away for being
anonymous, and reject a changed copy. With them off (the owner's decision) there is no real token
to test with, and the output says so. Prints alg, kid and pass/fail lines only, never a token.

Exit codes: 0 all checks passed, 1 a check failed, 2 not configured, 75 the issuer could not be
reached, so nothing was checked."""

import base64
import json
import os
import sys
import time
import uuid

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import ec

from relay_api.auth import TokenVerifier
from relay_api.errors import ApiError
from relay_api.settings import Settings


def _check(ok: bool, what: str) -> None:
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        raise SystemExit(1)


UNREACHABLE = 75  # EX_TEMPFAIL
SIGN_UP_OFF = {"anonymous_provider_disabled", "signup_disabled"}  # Supabase Auth error codes


def _reached(status: int) -> None:
    if status == 429 or status >= 500:
        print(f"issuer unavailable -> {status}")
        raise SystemExit(UNREACHABLE)


def main() -> int:
    try:
        return _checks()
    except httpx.HTTPError as exc:
        print(f"issuer unreachable: {type(exc).__name__}")
        return UNREACHABLE


def _checks() -> int:
    url = os.environ.get("RELAY_SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("RELAY_SUPABASE_PUBLISHABLE_KEY", "")
    if not url or not key:
        print("RELAY_SUPABASE_URL and RELAY_SUPABASE_PUBLISHABLE_KEY are required", file=sys.stderr)
        return 2
    issuer = f"{url}/auth/v1"
    with httpx.Client(timeout=15) as c:
        jwks = c.get(f"{issuer}/.well-known/jwks.json")
        _reached(jwks.status_code)
        keys = jwks.json().get("keys") if jwks.status_code == 200 else None
        _check(bool(keys), "JWKS endpoint publishes keys")
        algorithms = {str(k.get("alg")) for k in keys}
        _check(algorithms <= {"ES256", "RS256"}, f"the issuer's keys are asymmetric ({algorithms})")
        kid = str(keys[0].get("kid"))
        r = c.post(
            f"{issuer}/signup",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
            json={},  # anonymous sign-in: no email or phone
        )
        _reached(r.status_code)

    verifier = TokenVerifier(
        Settings(
            environment="test",
            jwt_issuer=issuer,
            jwt_audience="authenticated",
            jwt_jwks_url=f"{issuer}/.well-known/jwks.json",
            jwt_role_claim="app_metadata.relay_role",
        )
    )
    claims = {
        "sub": str(uuid.uuid4()),
        "iss": issuer,
        "aud": "authenticated",
        "exp": int(time.time()) + 600,
    }
    ours, head = ec.generate_private_key(ec.SECP256R1()), {"kid": kid}
    forged = {
        "a token signed with another key": jwt.encode(claims, ours, "ES256", headers=head),
        "an HS256 token": jwt.encode(claims, "guess" * 8, "HS256", headers=head),
    }
    if r.status_code == 200:
        token = str(r.json().get("access_token", ""))
        _check(bool(token), "anonymous sign-in gives a token")
        header = jwt.get_unverified_header(token)
        print(f"info alg={header.get('alg')} kid={header.get('kid', '-')}")
        _check(_refusal(verifier, token) == "AnonymousSignIn", "guest: good signature, turned away")
        first, payload, signature = token.split(".")
        changed = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        changed |= {"sub": str(uuid.uuid4()), "is_anonymous": False}
        payload = base64.urlsafe_b64encode(json.dumps(changed).encode()).rstrip(b"=").decode()
        forged["a changed guest token"] = f"{first}.{payload}.{signature}"
        print("info anonymous sign-ins are still on in the project")
    else:
        _check(_error_code(r) in SIGN_UP_OFF, f"no sign-up without an invitation ({r.status_code})")
        print("info no real token was tested: nobody can sign up without an invitation")
    for name, bad in forged.items():
        reason = _refusal(verifier, bad)
        _check(reason not in (None, "AnonymousSignIn"), f"{name} rejected ({reason})")
    return 0


def _error_code(r: httpx.Response) -> str:
    try:
        return str(r.json().get("error_code"))
    except (AttributeError, ValueError):
        return ""


def _refusal(verifier: TokenVerifier, token: str) -> str | None:
    """Why the verifier turns a token away; None when it accepts it."""
    try:
        verifier.verify(token)
    except ApiError as exc:
        reason = str(exc.details.get("reason"))
        if reason == "PyJWKClientConnectionError":
            print("issuer unreachable: its keys could not be fetched")
            raise SystemExit(UNREACHABLE) from None
        return reason
    return None


if __name__ == "__main__":
    raise SystemExit(main())
