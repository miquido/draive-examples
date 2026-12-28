from collections.abc import Sequence
from typing import Annotated

from draive import ctx, tool

from integrations.tavily import Article, TavilyError, TavilySearch

__all__ = ("search_news",)


@tool(
    description="Search recent news articles",
    # results go to the curator as they are, without another completion rewriting them
    handling="output",
)
async def search_news(
    topic: Annotated[str, "Topic to search"],
    days_back: Annotated[int, "Number of days to look back"] = 7,
    language: Annotated[str, "Preferred source language locale"] = "en-US",
    country: Annotated[str, "Preferred source country code"] = "US",
) -> str:
    try:
        articles: Sequence[Article] = await TavilySearch.search(
            topic=topic,
            days_back=days_back,
            language=language,
            country=country,
        )

    except TavilyError as exc:
        # not a `ToolError` - the curator has to get it, not the searcher which would try again
        ctx.log_error("News search failed", exception=exc)
        return f'<news status="error">{exc}</news>'

    if not articles:
        ctx.log_warning("News search provided no results")
        return '<news status="ok">News search provided no results for requested parameters</news>'

    return f'<news status="success">{"\n".join(article.render() for article in articles)}</news>'
