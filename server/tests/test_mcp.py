from datetime import date
from typing import Any

import pytest
from draive import ToolError, ToolException, ToolsProvider, ctx
from draive.fastapi import ServerContext, application
from draive.httpx import HTTPXClient
from draive.mcp import MCPClient
from httpx2 import ASGITransport

from api.routes import mcp_router, mcp_server
from features.calendar.tools import add_working_days, count_working_days
from solutions.jwt import JWTSessionClaims, JWTUnauthorized, JWTVerification


async def _verifying(token: str, /, **_: Any) -> JWTSessionClaims:
    if token != "token":
        raise JWTUnauthorized("Token is not valid")

    return JWTSessionClaims(claims={})


@pytest.mark.asyncio
async def test_mcp_client_calls_a_tool() -> None:
    app = application(
        ServerContext(JWTVerification(verifying=_verifying), disposables=(mcp_server,)),
        routers=(mcp_router,),
    )
    async with (
        app.router.lifespan_context(app),
        HTTPXClient(transport=ASGITransport(app)) as http,
        ctx.scope(
            "test",
            disposables=(
                MCPClient.streamable_http(
                    url="http://localhost/mcp",
                    headers={"Authorization": "Bearer token"},
                    http_client=http.request,
                ),
            ),
        ),
    ):
        toolbox = await ToolsProvider.toolbox()
        assert set(toolbox.tools) == {"add_working_days", "count_working_days"}

        result = await toolbox.call("add_working_days", {"start": "2026-12-31", "days": 2})
        assert result.to_str() == "2027-01-04, Monday"

        with pytest.raises(ToolException, match="ends before it starts"):
            await toolbox.call("count_working_days", {"start": "2026-12-31", "end": "2026-12-30"})


@pytest.mark.asyncio
async def test_working_days_skip_weekends() -> None:
    friday, saturday, monday = date(2027, 1, 1), date(2027, 1, 2), date(2027, 1, 4)
    async with ctx.scope("test"):
        assert await count_working_days(start=friday, end=monday) == "2"
        assert await count_working_days(start=saturday, end=saturday) == "0"
        assert await add_working_days(start=friday, days=1) == "2027-01-04, Monday"
        assert await add_working_days(start=saturday, days=5) == "2027-01-08, Friday"

        with pytest.raises(ToolError, match="too far"):
            await add_working_days(start=friday, days=10**9)
