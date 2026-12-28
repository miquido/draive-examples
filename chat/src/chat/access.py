from asyncio import to_thread
from hashlib import scrypt, sha256
from hmac import compare_digest, new
from time import time
from typing import Final, Self

from draive import State, ctx
from paive import Endpoint, address, update
from paive.markup import htmx
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from chat import routes

__all__ = (
    "Access",
    "AccessMiddleware",
)

_PUBLIC_PATHS: Final[frozenset[str]] = frozenset(("/sign-in", "/health"))
_ASSETS_PATH: Final[str] = "/assets/"  # styles and scripts of paive, the sign in page needs them

_COOKIE: Final[str] = "chat-session"
_LIFETIME: Final[int] = 7 * 24 * 60 * 60  # seconds


class Access(State):
    """Who may use the chat - anyone, or those who signed in with the password.

    A session is a cookie with the time it ends at, signed by a key derived from the password. The
    server keeps no sessions: every worker verifies them and changing the password ends them all.
    """

    key: bytes | None  # None leaves the chat open

    @classmethod
    def of(cls, password: str | None, /) -> Self:
        return cls(key=_derived(password) if password else None)

    @property
    def protected(self) -> bool:
        return self.key is not None

    async def accepts(self, password: str, /) -> bool:
        return self.key is not None and compare_digest(
            await to_thread(_derived, password),
            self.key,
        )

    def allows(self, request: Request, /) -> bool:
        if self.key is None:
            return True

        ends, _, signature = request.cookies.get(_COOKIE, "").partition(".")
        # the time is read only from a cookie signed here, so it is a number
        return (
            compare_digest(signature.encode(), _signature(self.key, ends).encode())
            and int(ends) > time()
        )

    def start_session(self, request: Request, response: Response, /) -> None:
        if self.key is None:
            return

        ends: str = str(int(time()) + _LIFETIME)
        response.set_cookie(
            _COOKIE,
            f"{ends}.{_signature(self.key, ends)}",
            max_age=_LIFETIME,
            httponly=True,
            samesite="lax",
            secure=request.url.scheme == "https",
        )

    @staticmethod
    def end_session(response: Response, /) -> None:
        response.delete_cookie(_COOKIE, httponly=True, samesite="lax")


def _derived(password: str, /) -> bytes:
    # slow on purpose - neither signing in nor a stolen cookie is a cheap way to guess the password
    return scrypt(password.encode(), salt=b"chat-session", n=2**15, r=8, p=1, maxmem=2**26)


def _signature(key: bytes, ends: str, /) -> str:
    return new(key, ends.encode(), sha256).hexdigest()


class AccessMiddleware:
    """Lets only signed in users in - every route is protected unless it is listed as public."""

    def __init__(self, app: ASGIApp) -> None:
        self._app: ASGIApp = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or self._allowed(request := Request(scope)):
            await self._app(scope, receive, send)
            return

        response: Response
        if htmx.request(request) is None:
            response = RedirectResponse(address(routes.sign_in_page), status_code=303)

        else:  # a page which outlived its session
            response = update(navigate=Endpoint(routes.sign_in_page))

        await response(scope, receive, send)

    def _allowed(self, request: Request, /) -> bool:
        path: str = request.scope["path"]
        return (
            path in _PUBLIC_PATHS
            or path.startswith(_ASSETS_PATH)
            or ctx.state(Access).allows(request)
        )
