"""Print a fresh dev key pair and a one-hour ES256 token for a random owner, as JSON
{"public_pem", "token", "owner_id"}. An optional argv[1] sets the role claim (e.g. admin).
For local dev and CI e2e only: the API accepts the public key through
RELAY_JWT_DEV_PUBLIC_KEY_PEM (never in prod)."""

import json
import sys
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

ISSUER = "https://dev.relay.invalid"
AUDIENCE = "relay"


def main() -> int:
    private = ec.generate_private_key(ec.SECP256R1())
    public_pem = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    now = datetime.now(UTC)
    owner = str(uuid.uuid4())
    claims = {
        "sub": owner,
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=1)).timestamp()),
    }
    if len(sys.argv) > 1:
        claims["role"] = sys.argv[1]
    token = jwt.encode(claims, private, algorithm="ES256")
    json.dump({"public_pem": public_pem.decode(), "token": token, "owner_id": owner}, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
