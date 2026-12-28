from typing import Final

from draive import getenv_int, getenv_str

__all__ = (
    "API_BASE_URL",
    "API_TOKEN",
    "AUTH_TOKEN_AUDIENCE",
    "AUTH_TOKEN_ISSUER",
)

API_BASE_URL: Final[str] = getenv_str(
    "CLI_API_BASE_URL",
    default=(
        f"http://{getenv_str('SERVER_HOST', default='127.0.0.1')}"
        f":{getenv_int('SERVER_PORT', default=8888)}"
    ),
)
API_TOKEN: Final[str | None] = getenv_str(
    "CLI_API_TOKEN",
)
AUTH_TOKEN_ISSUER: Final[str] = getenv_str(
    "AUTH_TOKEN_ISSUER",
    default="issuer",
)
AUTH_TOKEN_AUDIENCE: Final[str] = getenv_str(
    "AUTH_TOKEN_AUDIENCE",
    default="audience",
)
