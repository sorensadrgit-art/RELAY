"""Shared test helpers: a dev ES256 key pair and a token minter. The private key
lives only in test memory; the public PEM is injected through Settings."""

import base64
import hashlib
import hmac
import json
import time
import uuid
from collections.abc import Callable
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from relay_api.settings import Settings

ISSUER = "https://dev.relay.invalid"
AUDIENCE = "relay"


class DevKeys:
    def __init__(self) -> None:
        self.private = ec.generate_private_key(ec.SECP256R1())
        self.public_pem = (
            self.private.public_key()
            .public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
            )
            .decode()
        )

    def mint(
        self,
        sub: str | uuid.UUID | None = None,
        *,
        role: str | None = None,
        exp_delta_s: int = 3600,
        iss: str = ISSUER,
        aud: str = AUDIENCE,
        alg: str = "ES256",
        key: Any = None,
        extra: dict[str, Any] | None = None,
    ) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "sub": str(sub or uuid.uuid4()),
            "iss": iss,
            "aud": aud,
            "iat": now,
            "exp": now + exp_delta_s,
        }
        if role is not None:
            claims["role"] = role
        claims.update(extra or {})
        return jwt.encode(claims, key or self.private, algorithm=alg)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def forged_token(claims: dict[str, Any], alg: str, hmac_secret: str | None = None) -> str:
    """Build a token PyJWT's encoder refuses to make: alg=none, or HS256 keyed with a
    public key (algorithm-confusion attack). The verifier must reject both."""
    header = _b64(json.dumps({"alg": alg, "typ": "JWT"}).encode())
    payload = _b64(json.dumps(claims).encode())
    signing_input = f"{header}.{payload}".encode()
    if alg == "none":
        return f"{header}.{payload}."
    assert hmac_secret is not None
    sig = hmac.new(hmac_secret.encode(), signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64(sig)}"


def standard_claims(sub: str | None = None, exp_delta_s: int = 3600) -> dict[str, Any]:
    now = int(time.time())
    return {
        "sub": sub or str(uuid.uuid4()),
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + exp_delta_s,
    }


@pytest.fixture(scope="session")
def dev_keys() -> DevKeys:
    return DevKeys()


@pytest.fixture
def settings(dev_keys: DevKeys) -> Settings:
    return Settings(
        environment="test",
        jwt_issuer=ISSUER,
        jwt_audience=AUDIENCE,
        jwt_dev_public_key_pem=dev_keys.public_pem,
    )


MintToken = Callable[..., str]


@pytest.fixture
def mint_token(dev_keys: DevKeys) -> MintToken:
    return dev_keys.mint
