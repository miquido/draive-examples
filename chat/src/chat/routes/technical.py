from starlette.requests import Request
from starlette.responses import Response

__all__ = ("health",)


async def health(request: Request) -> Response:
    return Response(status_code=204)
