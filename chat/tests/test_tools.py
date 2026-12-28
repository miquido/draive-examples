from typing import Any

import pytest
from draive import HTTPClient, HTTPResponse, ToolError, ctx

from features.chat.tools import calculate, fetch_page

PUBLIC = "http://93.184.215.14"  # an address, so that no name is resolved


async def _web(method: str, /, *, url: str, **_: Any) -> HTTPResponse:
    match url.removeprefix(PUBLIC):
        case "/page":
            return HTTPResponse(
                status_code=200,
                headers={},
                body=b"<html><script>run()</script><p>Some  text</p></html>",
            )

        case "/moved":
            return HTTPResponse(status_code=302, headers={"location": "/page"}, body=b"")

        case "/inside":
            return HTTPResponse(
                status_code=302,
                headers={"location": "http://169.254.169.254/latest/meta-data"},
                body=b"",
            )

        case _:
            raise AssertionError(f"Requested {url}")


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ("/page", "/moved"))
async def test_page_is_fetched_as_text(path: str) -> None:
    async with ctx.scope("test", HTTPClient(requesting=_web)):
        assert await fetch_page(url=PUBLIC + path) == "Some text"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    (
        f"{PUBLIC}/inside",  # redirects are checked as well
        "http://127.0.0.1/",
        "http://localhost/",
        "http://10.0.0.1/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "file:///etc/passwd",
    ),
)
async def test_page_with_not_public_address_is_refused(url: str) -> None:
    async with ctx.scope("test", HTTPClient(requesting=_web)):
        with pytest.raises(ToolError, match="only public"):
            await fetch_page(url=url)


@pytest.mark.asyncio
async def test_calculation_tells_what_went_wrong() -> None:
    async with ctx.scope("test"):
        assert await calculate(expression="(12 + 30) * 2 / 7") == "12.0"

        for expression in ("1 / 0", "9 ** 9 ** 9", "__import__('os')"):
            with pytest.raises(ToolError):
                await calculate(expression=expression)
