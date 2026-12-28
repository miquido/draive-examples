import json
from time import time
from typing import Any

import pytest
from draive.fastapi import ServerContext, application
from joserfc.jwk import KeySet, RSAKey
from joserfc.jwt import encode
from starlette.testclient import TestClient

from api.routes import conversation_router, mcp_router, mcp_server, technical_router
from solutions.jwt import JWTForbidden, local_jwt_verification

KEY: RSAKey = RSAKey.generate_key(2048, {"kid": "test"})
FOREIGN_KEY: RSAKey = RSAKey.generate_key(2048, {"kid": "test"})


def _token(key: RSAKey = KEY, **claims: Any) -> str:
    return encode(
        {"alg": "RS256", "kid": key.kid},
        {"iss": "issuer", "aud": "audience", "exp": int(time()) + 60, **claims},
        key,
    )


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("AUTH_TOKEN_SETS", json.dumps(KeySet([KEY]).as_dict(private=False)))
    return TestClient(
        application(
            ServerContext(local_jwt_verification(), disposables=(mcp_server,)),
            routers=(conversation_router, mcp_router, technical_router),
        ),
        base_url="http://localhost",
    )


@pytest.mark.parametrize(
    ("path", "accepted"),
    (
        ("/api/v1/conversation/prepare", 200),
        ("/mcp", 405),  # let in, where only POST is served
    ),
)
@pytest.mark.parametrize(
    ("authorization", "refused"),
    (
        (f"Bearer {_token()}", None),
        (None, 401),
        (_token(), 401),
        ("Bearer invalid", 401),
        (f"Bearer {_token(FOREIGN_KEY)}", 401),
        (f"Bearer {_token(exp=1)}", 403),
        (f"Bearer {_token(aud='')}", 403),
    ),
    ids=("valid", "missing", "not bearer", "malformed", "foreign key", "expired", "no audience"),
)
def test_route_requires_a_valid_token(
    client: TestClient,
    authorization: str | None,
    refused: int | None,
    path: str,
    accepted: int,
) -> None:
    with client:
        response = client.get(
            path,
            headers={"Authorization": authorization} if authorization else {},
        )

    assert response.status_code == (refused or accepted)


def test_health_is_public(client: TestClient) -> None:
    with client:
        assert client.get("/health").status_code == 204


@pytest.mark.asyncio
async def test_requested_claims_are_verified(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_TOKEN_SETS", json.dumps(KeySet([KEY]).as_dict(private=False)))
    verification = local_jwt_verification()

    session = await verification.verify(_token(), claims={"aud": "audience", "iss": "issuer"})
    assert session.claims["aud"] == "audience"

    with pytest.raises(JWTForbidden):
        await verification.verify(_token(), claims={"aud": "other"})
