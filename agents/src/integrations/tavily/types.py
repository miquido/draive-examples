from collections.abc import Sequence
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Annotated, Any, Protocol, runtime_checkable
from xml.sax.saxutils import escape  # nosec: B406

from draive import Alias, State, Validator, ctx

__all__ = (
    "Article",
    "TavilyError",
    "TavilyExtracting",
    "TavilySearching",
)


class TavilyError(Exception):
    """Raised when a Tavily request fails or gives no usable result."""


def _date(value: Any) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value

    try:
        return parsedate_to_datetime(value)  # i.e. Tue, 23 Jun 2026 08:00:00 GMT

    except TypeError, ValueError:
        ctx.log_warning(f"Tavily search result has an invalid date: {value}")
        return None  # an article without a date is still a source


class Article(State):
    """A search result, decoded from the Tavily response - aliases are the names used there."""

    title: str = ""
    url: str
    # only news results have a date
    published_at: Annotated[datetime | None, Alias("published_date"), Validator(_date)] = None
    description: Annotated[str, Alias("content")] = ""

    def render(self) -> str:
        # the date is stated also when missing - agents judge how recent a source is by it
        published_at: str = self.published_at.date().isoformat() if self.published_at else "unknown"
        return (
            "<article>"
            f"<title>{escape(self.title)}</title>"
            f"<url>{escape(self.url)}</url>"
            f"<published_at>{published_at}</published_at>"
            f"<description>{escape(self.description)}</description>"
            "</article>"
        )


@runtime_checkable
class TavilySearching(Protocol):
    async def __call__(
        self,
        *,
        topic: str,
        days_back: int,
        language: str,
        country: str,
    ) -> Sequence[Article]: ...


@runtime_checkable
class TavilyExtracting(Protocol):
    async def __call__(
        self,
        *,
        url: str,
    ) -> str: ...
