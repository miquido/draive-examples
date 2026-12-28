from collections.abc import Mapping
from typing import Any, Protocol, runtime_checkable

from draive import State

__all__ = (
    "JWTForbidden",
    "JWTSessionClaims",
    "JWTUnauthorized",
    "JWTVerifying",
)


class JWTUnauthorized(Exception):
    """Raised when a token is not signed by any of the known keys."""


class JWTForbidden(Exception):
    """Raised when claims of a properly signed token do not allow the access."""


class JWTSessionClaims(State):
    claims: Mapping[str, Any]


@runtime_checkable
class JWTVerifying(Protocol):
    async def __call__(
        self,
        token: str,
        /,
        *,
        claims: Mapping[str, str],
    ) -> JWTSessionClaims: ...
