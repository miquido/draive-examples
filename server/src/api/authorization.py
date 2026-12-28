from collections.abc import Callable, Coroutine
from typing import Any

from draive import ctx
from fastapi import HTTPException, Request, Response
from fastapi.routing import APIRoute

from solutions.jwt import JWTForbidden, JWTSessionClaims, JWTUnauthorized, JWTVerification

__all__ = ("JWTAuthorizedAPIRoute",)


class JWTAuthorizedAPIRoute(APIRoute):
    """Route answering only to requests with a valid token.

    The handler finds claims of the token with `ctx.state(JWTSessionClaims)`.
    """

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        route_handler: Callable[[Request], Coroutine[Any, Any, Response]]
        route_handler = super().get_route_handler()

        async def authorized_route_handler(request: Request) -> Response:
            with ctx.updating(await _session_claims(request)):
                return await route_handler(request)

        return authorized_route_handler


async def _session_claims(request: Request) -> JWTSessionClaims:
    try:
        match request.headers.get("Authorization", "").split():
            case ["Bearer", token]:
                return await JWTVerification.verify(token)

            case _:
                raise JWTUnauthorized("Missing or malformed authorization header")

    # what went wrong stays in the logs - the response tells it to nobody
    except (JWTUnauthorized, JWTForbidden) as exc:
        ctx.log_warning("Invalid JWT authorization", exception=exc)
        raise HTTPException(
            status_code=401 if isinstance(exc, JWTUnauthorized) else 403,
            detail="Invalid authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
