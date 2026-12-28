import json
from collections.abc import Mapping, Sequence
from typing import Any

from draive import HTTPClient, HTTPClientError, HTTPResponse, State, ValidationError, ctx

from integrations.tavily.config import TavilyConfig
from integrations.tavily.state import TavilySearch
from integrations.tavily.types import Article, TavilyError

__all__ = ("tavily",)


def tavily() -> TavilySearch:
    """Tavily accessed over the `HTTPClient` and with the `TavilyConfig` of the current scope."""
    return TavilySearch(
        searching=_search,
        extracting=_extract,
    )


class _SearchResponse(State):
    results: Sequence[Mapping[str, Any]]


async def _search(
    *,
    topic: str,
    days_back: int,
    language: str,
    country: str,
) -> Sequence[Article]:
    config: TavilyConfig = ctx.state(TavilyConfig)
    response: _SearchResponse = await _request(
        config.search_url,
        {
            # the api has no parameters for these
            "query": f"{topic} (language: {language}, country: {country})",
            "topic": config.search_topic,
            "days": max(days_back, 1),
            "max_results": config.max_results,
        },
        response=_SearchResponse,
    )
    articles: list[Article] = []
    for result in response.results:
        try:
            articles.append(Article.from_mapping(result, ignore_extra=True))

        except ValidationError as exc:  # one incomplete result does not spoil the others
            ctx.log_warning("Skipping invalid Tavily search result", exception=exc)

    return articles


class _ExtractedPage(State):
    raw_content: str


class _ExtractResponse(State):
    results: Sequence[_ExtractedPage]


async def _extract(
    *,
    url: str,
) -> str:
    config: TavilyConfig = ctx.state(TavilyConfig)
    response: _ExtractResponse = await _request(
        config.extract_url,
        {
            "urls": [url],
            "extract_depth": config.extract_depth,
            "format": "text",
            "timeout": config.timeout,
        },
        response=_ExtractResponse,
    )
    for page in response.results:
        if page.raw_content.strip():
            return page.raw_content

    raise TavilyError("Tavily extracted no text from the page")


async def _request[Response: State](
    url: str,
    payload: Mapping[str, Any],
    /,
    *,
    response: type[Response],
) -> Response:
    config: TavilyConfig = ctx.state(TavilyConfig)
    try:
        http_response: HTTPResponse = await HTTPClient.post(
            url=url,
            headers={
                "Authorization": f"Bearer {config.api_key}",
                "Content-Type": "application/json",
            },
            body=json.dumps(payload).encode(),
            timeout=config.timeout,
        )
        if http_response.status_code != 200:  # noqa: PLR2004
            raise TavilyError(f"Tavily request failed with status {http_response.status_code}")

        # the response has more than is used here
        return response.from_json(await http_response.body(), ignore_extra=True)

    except HTTPClientError as exc:
        raise TavilyError(f"Tavily request failed: {exc}") from exc

    except ValueError as exc:
        raise TavilyError("Tavily gave an unexpected response") from exc
