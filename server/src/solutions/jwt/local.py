import json
from collections.abc import Mapping

from draive import getenv_str
from joserfc.errors import JoseError
from joserfc.jwk import KeySet
from joserfc.jwt import ClaimsOption, JWTClaimsRegistry, Token, decode

from solutions.jwt.state import JWTVerification
from solutions.jwt.types import JWTForbidden, JWTSessionClaims, JWTUnauthorized

__all__ = ("local_jwt_verification",)


def local_jwt_verification() -> JWTVerification:
    """Verification with the public keys from `AUTH_TOKEN_SETS`, without asking any service.

    Accepts only tokens issued by `AUTH_TOKEN_ISSUER` for `AUTH_TOKEN_AUDIENCE` - others may be
    signed with the same keys, but were given to access something else.
    """
    expected: Mapping[str, str] = {
        "iss": getenv_str("AUTH_TOKEN_ISSUER", required=True),
        "aud": getenv_str("AUTH_TOKEN_AUDIENCE", required=True),
    }
    try:
        keys: KeySet = KeySet.import_key_set(
            json.loads(getenv_str("AUTH_TOKEN_SETS", required=True)),
        )

    except Exception as exc:
        raise ValueError("Invalid auth configuration format") from exc

    async def verifying(
        token: str,
        /,
        *,
        claims: Mapping[str, str],
    ) -> JWTSessionClaims:
        try:
            decoded: Token = decode(
                token,
                key=keys,
                algorithms=["ES256", "RS256"],
            )

        except JoseError as exc:
            raise JWTUnauthorized("Token is not valid") from exc

        try:
            JWTClaimsRegistry(
                now=None,
                leeway=0,
                **{
                    "exp": ClaimsOption(essential=True, allow_blank=False),
                    **{
                        claim: ClaimsOption(essential=True, allow_blank=False, value=value)
                        for claim, value in {**expected, **claims}.items()
                    },
                },
            ).validate(decoded.claims)

        except JoseError as exc:
            raise JWTForbidden("Token claims do not allow the access") from exc

        return JWTSessionClaims(claims=decoded.claims)

    return JWTVerification(verifying=verifying)
