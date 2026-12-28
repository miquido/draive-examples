import ast
import re
from asyncio import get_running_loop, timeout
from collections.abc import Callable
from datetime import datetime
from html.parser import HTMLParser
from ipaddress import IPv4Address, IPv6Network, ip_address
from socket import SOCK_STREAM
from typing import Annotated
from urllib.parse import SplitResult, urljoin, urlsplit

from draive import (
    HTTPClient,
    HTTPResponse,
    Toolbox,
    ToolError,
    ToolsProvider,
    asynchronous,
    ctx,
    tool,
)
from draive.mcp import MCPException

__all__ = ("available_tools",)

HTTP_ERROR_STATUS: int = 400
HTTP_REDIRECTS: frozenset[int] = frozenset((301, 302, 303, 307, 308))
MAX_REDIRECTS: int = 5
MAX_PAGE_SIZE: int = 2 * 1024 * 1024
MAX_PAGE_TEXT: int = 6000
PAGE_TIMEOUT: float = 20
_PLAIN_HOST: re.Pattern[str] = re.compile(r"[A-Za-z0-9._:-]+")
_IPV6_UNICAST: IPv6Network = IPv6Network("2000::/3")
MAX_POWER_BITS: int = 10_000  # larger powers would hold the server while they are calculated


@tool(description="Get the current date and time")
async def current_time() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _add(a: float, b: float) -> float:
    return a + b


def _sub(a: float, b: float) -> float:
    return a - b


def _mul(a: float, b: float) -> float:
    return a * b


def _div(a: float, b: float) -> float:
    return a / b


def _floordiv(a: float, b: float) -> float:
    return a // b


def _mod(a: float, b: float) -> float:
    return a % b


def _pow(a: float, b: float) -> float:
    # only integers grow without a limit, floats overflow
    if isinstance(a, int) and isinstance(b, int) and a.bit_length() * b > MAX_POWER_BITS:
        raise ValueError("Power is too large")

    return a**b


def _neg(a: float) -> float:
    return -a


def _pos(a: float) -> float:
    return +a


_OPERATORS: dict[type, Callable[..., float]] = {
    ast.Add: _add,
    ast.Sub: _sub,
    ast.Mult: _mul,
    ast.Div: _div,
    ast.FloorDiv: _floordiv,
    ast.Mod: _mod,
    ast.Pow: _pow,
    ast.USub: _neg,
    ast.UAdd: _pos,
}


def _evaluate(node: ast.expr) -> float:
    match node:
        case ast.Constant(value=int() | float() as value):
            return value

        case ast.BinOp(left=left, op=op, right=right) if type(op) in _OPERATORS:
            return _OPERATORS[type(op)](_evaluate(left), _evaluate(right))

        case ast.UnaryOp(op=op, operand=operand_node) if type(op) in _OPERATORS:
            return _OPERATORS[type(op)](_evaluate(operand_node))

        case _:
            raise ValueError("Unsupported expression")


@tool(description="Evaluate an arithmetic expression, i.e. (12 + 30) * 2 / 7")
async def calculate(
    expression: Annotated[str, "Arithmetic expression using numbers and + - * / // % ** only"],
) -> str:
    try:
        return str(_evaluate(ast.parse(expression.strip(), mode="eval").body))

    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError) as exc:
        raise ToolError(f"Calculation failed: {exc}") from exc


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skipped: int = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "noscript", "svg"):
            self._skipped += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript", "svg") and self._skipped:
            self._skipped -= 1

    def handle_data(self, data: str) -> None:
        if not self._skipped and (text := data.strip()):
            self.parts.append(text)


async def _is_public(url: str) -> bool:
    parts: SplitResult = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False

    # any other character is encoded by the client in its own way - it could connect to another
    # host than the one checked here, so international names have to be encoded already (xn--)
    if _PLAIN_HOST.fullmatch(parts.hostname) is None:
        return False

    # each address of the name has to be public, whichever of them the client connects to. It
    # resolves the name again when connecting, so a server changing its records in between (DNS
    # rebinding) is not stopped here - deploy with an egress filter where that matters
    resolved = await get_running_loop().getaddrinfo(
        parts.hostname,
        parts.port,
        type=SOCK_STREAM,
    )
    addresses = tuple(ip_address(address[0]) for *_, address in resolved)
    return all(
        address.is_global
        and not address.is_multicast
        # the rest of IPv6 is not assigned or holds IPv4 addresses, private ones included
        and (isinstance(address, IPv4Address) or address in _IPV6_UNICAST)
        for address in addresses
    )


async def _page(url: str) -> bytes:
    # redirects are followed here, not by the client, to check where each of them leads
    for _ in range(MAX_REDIRECTS + 1):
        if not await _is_public(url):
            raise ValueError("only public http(s) urls can be fetched")

        response: HTTPResponse = await HTTPClient.get(url=url, follow_redirects=False, stream=True)
        async with ctx.closing(response.stream_body()) as body:
            location: str | None = response.headers.get("location")
            if response.status_code in HTTP_REDIRECTS and location:
                url = urljoin(url, location)
                continue

            if response.status_code >= HTTP_ERROR_STATUS:
                raise ValueError(f"status code {response.status_code}")

            content = bytearray()
            async for chunk in body:
                content += chunk
                if len(content) >= MAX_PAGE_SIZE:
                    break  # the beginning of a large page is enough

            return bytes(content[:MAX_PAGE_SIZE])

    raise ValueError("too many redirects")


@asynchronous  # reading a large page takes long enough to hold everyone else served
def _page_text(page: bytes) -> str:
    if b"\0" in page:  # an image, an archive - the database would not store it as a text either
        raise ValueError("not a text page")

    extractor = _TextExtractor()
    extractor.feed(page.decode(errors="replace"))
    return re.sub(r"\s+", " ", " ".join(extractor.parts))[:MAX_PAGE_TEXT]


@tool(description="Fetch a web page and return its readable text")
async def fetch_page(
    url: Annotated[str, "Full http(s) url of the web page"],
) -> str:
    try:
        async with timeout(PAGE_TIMEOUT):
            text: str = await _page_text(await _page(url))

        return text or "The page has no readable text"

    except Exception as exc:
        raise ToolError(f"Fetching failed: {str(exc) or type(exc).__name__}") from exc


_TOOLS = (current_time, calculate, fetch_page)


async def available_tools() -> Toolbox:
    """Tools of the chat, with those of an MCP server when one is configured."""
    if ctx.contains_state(ToolsProvider):
        try:
            # own tools go last, so a remote one can't take the place of any by using its name
            return await ToolsProvider.toolbox(*_TOOLS)

        except MCPException as exc:
            ctx.log_warning("Tools of the MCP server are not available", exception=exc)

    return Toolbox.of(_TOOLS)
