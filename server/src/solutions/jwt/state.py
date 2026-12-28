from collections.abc import Mapping

from draive import State, statemethod

from solutions.jwt.types import JWTSessionClaims, JWTVerifying

__all__ = ("JWTVerification",)

_NO_CLAIMS: Mapping[str, str] = {}


class JWTVerification(State):
    verifying: JWTVerifying

    @statemethod
    async def verify(
        self,
        token: str,
        /,
        *,
        claims: Mapping[str, str] = _NO_CLAIMS,
    ) -> JWTSessionClaims:
        """Claims of the token, which has to be valid and to have the requested ones."""
        return await self.verifying(token, claims=claims)
