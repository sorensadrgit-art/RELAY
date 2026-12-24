"""Prove RELAY's token verification against a real hosted issuer (Supabase Auth).

Env: RELAY_SUPABASE_URL (https://<ref>.supabase.co) and RELAY_SUPABASE_PUBLISHABLE_KEY
(the project's publishable/anon key; it is not a secret in the browser, but keep it out
of logs anyway). The project must have anonymous sign-ins enabled and sign with an
asymmetric key (ES256/RS256): RELAY rejects HS256 by design.

Checks: anonymous sign-in mints a token; the token's header is asymmetric; TokenVerifier
accepts it through the JWKS with role user; a tampered token and an HS256 forgery are
rejected. Prints alg, kid and pass/fail lines only, never the token or its subject."""

import base64
import json
import os
import sys
import uuid

import httpx
import jwt

from relay_api.auth import TokenVerifier
from relay_api.errors import ApiError
from relay_api.settings import Settings


def _check(ok: bool, what: str) -> None:
    print(("ok   " if ok else "FAIL ") + what)
    if not ok:
        raise SystemExit(1)


def main() -> int:
    url = os.environ.get("RELAY_SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("RELAY_SUPABASE_PUBLISHABLE_KEY", "")
    if not url or not key:
        print("RELAY_SUPABASE_URL and RELAY_SUPABASE_PUBLISHABLE_KEY are required", file=sys.stderr)
        return 2
    issuer = f"{url}/auth/v1"
    with httpx.Client(timeout=15) as c:
        r = c.post(
            f"{issuer}/signup",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
            json={},  # anonymous sign-in: no email or phone
        )
        _check(r.status_code == 200, f"anonymous sign-in -> {r.status_code}")
        token = r.json().get("access_token", "")
        _check(bool(token), "access token present")
        header = jwt.get_unverified_header(token)
        print(f"info alg={header.get('alg')} kid={header.get('kid', '-')}")
        _check(
            header.get("alg") in {"ES256", "RS256"},
            "issuer signs asymmetrically (HS256 means the legacy secret is still in use)",
        )
        jwks = c.get(f"{issuer}/.well-known/jwks.json")
        _check(jwks.status_code == 200 and jwks.json().get("keys"), "JWKS endpoint publishes keys")

    settings = Settings(
        environment="test",
        jwt_issuer=issuer,
        jwt_audience="authenticated",
        jwt_jwks_url=f"{issuer}/.well-known/jwks.json",
        jwt_role_claim="app_metadata.relay_role",
    )
    verifier = TokenVerifier(settings)
    principal = verifier.verify(token)
    _check(principal.role == "user", "verified through JWKS with role user")
    _check(isinstance(principal.owner_id, uuid.UUID), "owner id is the token subject")

    head, payload, sig = token.split(".")
    raw = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
    claims = json.loads(raw)
    claims["sub"] = str(uuid.uuid4())
    forged_payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    for name, bad in (
        ("tampered subject", f"{head}.{forged_payload}.{sig}"),
        ("HS256 forgery", jwt.encode(claims, "guess", algorithm="HS256")),
    ):
        try:
            verifier.verify(bad)
        except ApiError as exc:
            _check(exc.status == 401, f"{name} rejected ({exc.code})")
        else:
            _check(False, f"{name} rejected")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
