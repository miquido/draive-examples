import ast
import ipaddress
import re
from collections.abc import Callable
from datetime import datetime
from html.parser import HTMLParser
from typing import Annotated
from urllib.parse import urlparse

from draive import HTTPClient, HTTPResponse, tool

__all__ = ("TOOLS",)

HTTP_ERROR_STATUS: int = 400
MAX_PAGE_TEXT: int = 6000
MAX_EXPONENT: int = 1000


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
            operand: float = _evaluate(right)
            if isinstance(op, ast.Pow) and abs(operand) > MAX_EXPONENT:
                raise ValueError("Exponent is too large")

            return _OPERATORS[type(op)](_evaluate(left), operand)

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
        return f"Calculation failed: {exc}"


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


def _is_public(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False

    if parsed.hostname == "localhost" or parsed.hostname.endswith(".local"):
        return False

    try:
        address = ipaddress.ip_address(parsed.hostname)

    except ValueError:
        return True  # a domain name

    return address.is_global


@tool(description="Fetch a web page and return its readable text")
async def fetch_page(
    url: Annotated[str, "Full http(s) url of the web page"],
) -> str:
    if not _is_public(url):
        return "Only public http(s) urls can be fetched"

    try:
        response: HTTPResponse = await HTTPClient.get(url=url, follow_redirects=True, timeout=10)
        if response.status_code >= HTTP_ERROR_STATUS:
            return f"Fetching failed with status code {response.status_code}"

        extractor = _TextExtractor()
        extractor.feed((await response.body()).decode(errors="replace"))
        text: str = re.sub(r"\s+", " ", " ".join(extractor.parts))
        return text[:MAX_PAGE_TEXT] or "The page has no readable text"

    except Exception as exc:
        return f"Fetching failed: {exc}"


TOOLS = (current_time, calculate, fetch_page)
