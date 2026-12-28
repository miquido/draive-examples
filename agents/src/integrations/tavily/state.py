from collections.abc import Sequence

from draive import State, statemethod

from integrations.tavily.types import Article, TavilyExtracting, TavilySearching

__all__ = ("TavilySearch",)


class TavilySearch(State):
    """Searching news and reading pages with Tavily.

    Called on the class the methods use the instance of the current scope - `tavily()` in the
    application, one made of plain functions in tests.
    """

    searching: TavilySearching
    extracting: TavilyExtracting

    @statemethod
    async def search(
        self,
        *,
        topic: str,
        days_back: int,
        language: str,
        country: str,
    ) -> Sequence[Article]:
        return await self.searching(
            topic=topic,
            days_back=days_back,
            language=language,
            country=country,
        )

    @statemethod
    async def extract(
        self,
        *,
        url: str,
    ) -> str:
        return await self.extracting(url=url)
