import asyncio
import threading
import uuid
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from relay_api.auth import Principal, current_principal
from relay_api.main import create_app
from relay_api.settings import Settings
from tests.conftest import AUDIENCE, ISSUER, DevKeys, MintToken, forged_token, standard_claims


@pytest.fixture
def client(settings: Settings) -> TestClient:
    app: FastAPI = create_app(settings)

    @app.get("/whoami")
    async def whoami(principal: Principal = Depends(current_principal)) -> dict[str, str]:  # noqa: B008
        return {"owner_id": str(principal.owner_id), "role": principal.role}

    return TestClient(app)


def _get(client: TestClient, token: str | None):  # type: ignore[no-untyped-def]
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return client.get("/whoami", headers=headers)


def _assert_unauthenticated(response) -> None:  # type: ignore[no-untyped-def]
    assert response.status_code == 401
    body = response.json()
    assert body["code"] == "UNAUTHENTICATED"
    assert body["requestId"] == response.headers["x-request-id"]
    assert response.headers["www-authenticate"].startswith("Bearer")


def test_missing_token_401(client: TestClient) -> None:
    _assert_unauthenticated(_get(client, None))


def test_expired_token_401(client: TestClient, mint_token: MintToken) -> None:
    _assert_unauthenticated(_get(client, mint_token(exp_delta_s=-10)))


def test_wrong_issuer_401(client: TestClient, mint_token: MintToken) -> None:
    _assert_unauthenticated(_get(client, mint_token(iss="https://evil.invalid")))


def test_wrong_audience_401(client: TestClient, mint_token: MintToken) -> None:
    _assert_unauthenticated(_get(client, mint_token(aud="other")))


def test_hs256_rejected_401(client: TestClient, dev_keys: DevKeys) -> None:
    # Algorithm confusion: signing with the public PEM as an HMAC secret must fail.
    token = forged_token(standard_claims(), "HS256", hmac_secret=dev_keys.public_pem)
    _assert_unauthenticated(_get(client, token))


def test_unsigned_token_rejected_401(client: TestClient, dev_keys: DevKeys) -> None:
    _assert_unauthenticated(_get(client, forged_token(standard_claims(), "none")))


@pytest.mark.parametrize("claim", [True, "true", 1])
def test_an_anonymous_sign_in_401(client: TestClient, mint_token: MintToken, claim: object) -> None:
    response = _get(client, mint_token(extra={"is_anonymous": claim}))
    _assert_unauthenticated(response)
    assert response.json()["details"]["reason"] == "AnonymousSignIn"


def test_a_token_that_says_it_is_not_anonymous_is_fine(
    client: TestClient, mint_token: MintToken
) -> None:
    assert _get(client, mint_token(extra={"is_anonymous": False})).status_code == 200


def test_garbage_token_401(client: TestClient) -> None:
    _assert_unauthenticated(_get(client, "not.a.jwt"))


def test_non_uuid_sub_401(client: TestClient, mint_token: MintToken) -> None:
    _assert_unauthenticated(_get(client, mint_token(sub="alice")))


def test_valid_token_yields_principal_from_sub(client: TestClient, mint_token: MintToken) -> None:
    sub = uuid.uuid4()
    response = _get(client, mint_token(sub))
    assert response.status_code == 200
    assert response.json()["owner_id"] == str(sub)


def test_role_claim_defaults_user_and_unknown_role_rejected(
    client: TestClient, mint_token: MintToken
) -> None:
    assert _get(client, mint_token()).json()["role"] == "user"
    assert _get(client, mint_token(role="admin")).json()["role"] == "admin"
    _assert_unauthenticated(_get(client, mint_token(role="superuser")))


def test_non_string_role_claim_is_401_not_500(client: TestClient, mint_token: MintToken) -> None:
    """A list or dict at the role claim path is an invalid role, not a server error."""
    _assert_unauthenticated(_get(client, mint_token(extra={"role": ["admin"]})))
    _assert_unauthenticated(_get(client, mint_token(extra={"role": {"name": "admin"}})))


def test_prod_settings_refuse_dev_key(dev_keys: DevKeys) -> None:
    with pytest.raises(ValueError, match="DEV_PUBLIC_KEY"):
        Settings(
            environment="prod", jwt_dev_public_key_pem=dev_keys.public_pem, jwt_jwks_url="https://x"
        )


def test_dev_mode_without_any_key_rejects_every_token(mint_token: MintToken) -> None:
    app = create_app(Settings(environment="dev", jwt_issuer="https://dev.relay.invalid"))

    @app.get("/whoami")
    async def whoami(principal: Principal = Depends(current_principal)) -> dict[str, str]:  # noqa: B008
        return {"owner_id": str(principal.owner_id)}

    _assert_unauthenticated(_get(TestClient(app), mint_token()))


def test_jwks_issuer_accepts_token_and_rejects_unknown_kid(
    dev_keys: DevKeys, monkeypatch: pytest.MonkeyPatch
) -> None:
    import jwt
    from jwt.algorithms import ECAlgorithm

    jwk = ECAlgorithm.to_jwk(dev_keys.private.public_key(), as_dict=True)
    jwks = {"keys": [{**jwk, "kid": "k1", "alg": "ES256", "use": "sig"}]}
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: jwks)
    settings = Settings(
        environment="test",
        jwt_issuer=ISSUER,
        jwt_audience=AUDIENCE,
        jwt_jwks_url="https://issuer.invalid/jwks",
    )
    app: FastAPI = create_app(settings)

    @app.get("/whoami")
    async def whoami(principal: Principal = Depends(current_principal)) -> dict[str, str]:  # noqa: B008
        return {"owner_id": str(principal.owner_id)}

    client = TestClient(app)
    owner = uuid.uuid4()
    good = jwt.encode(
        standard_claims(str(owner)), dev_keys.private, algorithm="ES256", headers={"kid": "k1"}
    )
    assert _get(client, good).json() == {"owner_id": str(owner)}
    unknown = jwt.encode(
        standard_claims(str(owner)), dev_keys.private, algorithm="ES256", headers={"kid": "k2"}
    )
    _assert_unauthenticated(_get(client, unknown))
    _assert_unauthenticated(_get(client, dev_keys.mint(owner)))  # no kid at all


def test_supabase_shaped_token_is_accepted_with_a_role_claim_path(
    dev_keys: DevKeys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Hosted issuers put their own value in `role` (Supabase: "authenticated"); RELAY's
    role then lives at a configurable claim path and defaults to user when absent."""
    import jwt
    from jwt.algorithms import ECAlgorithm

    jwk = ECAlgorithm.to_jwk(dev_keys.private.public_key(), as_dict=True)
    jwks = {"keys": [{**jwk, "kid": "k1", "alg": "ES256", "use": "sig"}]}
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: jwks)
    issuer = "https://ref.supabase.co/auth/v1"
    settings = Settings(
        environment="test",
        jwt_issuer=issuer,
        jwt_audience="authenticated",
        jwt_jwks_url=f"{issuer}/.well-known/jwks.json",
        jwt_role_claim="app_metadata.relay_role",
    )
    app: FastAPI = create_app(settings)

    @app.get("/whoami")
    async def whoami(principal: Principal = Depends(current_principal)) -> dict[str, str]:  # noqa: B008
        return {"owner_id": str(principal.owner_id), "role": principal.role}

    client = TestClient(app)
    owner = uuid.uuid4()
    base = {
        **standard_claims(str(owner)),
        "iss": issuer,
        "aud": "authenticated",
        "role": "authenticated",
        "app_metadata": {"provider": "email"},
    }

    def mint(claims: dict[str, object]) -> str:
        return jwt.encode(claims, dev_keys.private, algorithm="ES256", headers={"kid": "k1"})

    assert _get(client, mint(base)).json() == {"owner_id": str(owner), "role": "user"}
    admin = {**base, "app_metadata": {"relay_role": "admin"}}
    assert _get(client, mint(admin)).json()["role"] == "admin"
    _assert_unauthenticated(_get(client, mint({**base, "app_metadata": {"relay_role": "root"}})))


def _jwks_app(fetch: Callable[[Any], Any], monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    import jwt

    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", fetch)
    app = create_app(Settings(environment="test", jwt_jwks_url="https://issuer.invalid/jwks"))

    @app.get("/whoami")
    async def whoami(principal: Principal = Depends(current_principal)) -> dict[str, str]:  # noqa: B008
        return {"owner_id": str(principal.owner_id)}

    return app


def _with_kid(dev_keys: DevKeys) -> str:
    import jwt

    claims = standard_claims(str(uuid.uuid4()))
    return jwt.encode(claims, dev_keys.private, algorithm="ES256", headers={"kid": "k1"})


def test_an_unreachable_issuer_is_not_the_users_fault(
    dev_keys: DevKeys, monkeypatch: pytest.MonkeyPatch
) -> None:
    import jwt

    def down(_self: Any) -> Any:
        raise jwt.PyJWKClientConnectionError("issuer.invalid did not answer")

    r = _get(TestClient(_jwks_app(down, monkeypatch)), _with_kid(dev_keys))
    assert r.status_code == 503 and r.json()["code"] == "SIGN_IN_UNAVAILABLE"
    assert "issuer.invalid" not in r.text


async def test_fetching_keys_does_not_stop_other_requests(
    dev_keys: DevKeys, monkeypatch: pytest.MonkeyPatch
) -> None:
    fetching = threading.Event()
    answered = threading.Event()

    def slow(_self: Any) -> Any:
        fetching.set()
        assert answered.wait(5), "health was not answered while the keys were fetched"
        return {"keys": []}

    app = _jwks_app(slow, monkeypatch)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        auth = {"Authorization": f"Bearer {_with_kid(dev_keys)}"}
        first = asyncio.create_task(c.get("/whoami", headers=auth))
        assert await asyncio.to_thread(fetching.wait, 5)
        assert (await c.get("/v1/health")).status_code == 200
        answered.set()
        assert (await first).status_code == 401
