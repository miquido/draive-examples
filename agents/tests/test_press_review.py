"""The whole team runs here - only the model, the web and Tavily are replaced in the scope."""

import json
from collections.abc import AsyncGenerator, Mapping
from typing import Any

import pytest
from draive import (
    GenerativeModel,
    HTTPClient,
    HTTPResponse,
    ModelToolRequest,
    MultimodalContent,
    TextContent,
    ctx,
)

from features.agents import manager_agent, render_press_review
from features.agents.writer import writer_agent
from features.tools import PageUnavailable, page_text, search_news
from integrations.tavily import TavilyConfig, tavily

ARTICLE_URL = "https://news.example/story?id=1&page=2"
ARTICLE_TEXT = "The probe has landed on the far side of the moon. " * 10
SOURCES = (
    "<topic><sources>"
    f"<source><url>{ARTICLE_URL.replace('&', '&amp;')}</url></source>"
    "<source><url>https://news.example/missing</url></source>"
    "</sources></topic>"
)
DRAFT = (
    "<article><used_sources><source>"
    f"<url>{ARTICLE_URL.replace('&', '&amp;')}</url><published_at>2026-06-23</published_at>"
    "</source></used_sources><title>Moon landing</title><body>It has landed.</body></article>"
)


async def _web(method: str, /, *, url: str, **extra: Any) -> HTTPResponse:
    match url:
        case "https://api.tavily.com/search":
            return _json(
                {
                    "query": "moon",  # the response has more than the example reads
                    "results": [
                        {
                            "title": "Landing <live>",
                            "url": ARTICLE_URL,
                            "content": "It landed",
                            "published_date": "Tue, 23 Jun 2026 08:00:00 GMT",
                            "score": 0.9,
                        },
                        {"title": "Undated", "url": "https://news.example/2", "content": ""},
                        {
                            "title": "Misdated",
                            "url": "https://news.example/3",
                            "content": "",
                            "published_date": "yesterday",
                        },
                        {"title": "Without an url", "url": None, "content": ""},
                    ],
                }
            )

        case "https://api.tavily.com/extract":
            return _json({"results": [], "failed_results": [{"url": url, "error": "failed"}]})

        case _ if url == ARTICLE_URL:
            return HTTPResponse(
                status_code=200,
                headers={"content-type": "text/html"},
                body=(
                    "<html><body><nav>Menu</nav><article class='article-header'>"
                    f"<p>{ARTICLE_TEXT}</p><div class='ad-slot'>Buy now!</div>"
                    "</article></body></html>"
                ).encode(),
            )

        case _:
            return HTTPResponse(status_code=404, headers={}, body=b"")


def _json(content: Mapping[str, Any]) -> HTTPResponse:
    return HTTPResponse(status_code=200, headers={}, body=json.dumps(content).encode())


def _scope(model: GenerativeModel | None = None) -> Any:
    return ctx.scope(
        "test",
        *((model,) if model is not None else ()),
        HTTPClient(requesting=_web),
        TavilyConfig(api_key="test"),
        tavily(),
    )


@pytest.mark.asyncio
async def test_search_states_when_articles_were_published() -> None:
    async with _scope():
        result: str = await search_news(topic="moon")

    assert "<title>Landing &lt;live&gt;</title>" in result
    assert [tag.content.to_str() for tag in MultimodalContent.of(result).tags("published_at")] == [
        "2026-06-23",
        "unknown",
        "unknown",
    ]


@pytest.mark.asyncio
async def test_page_text_is_the_article_alone() -> None:
    async with _scope():
        assert await page_text(ARTICLE_URL) == ARTICLE_TEXT.strip()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    (
        "http://127.0.0.1/",
        "http://[::1]/",
        "http://10.0.0.1/",
        "http://localhost./",
        "http://224.0.0.1/",
        "file:///etc",
    ),
)
async def test_page_text_refuses_addresses_which_are_not_public(url: str) -> None:
    async with _scope():
        with pytest.raises(PageUnavailable, match="public"):
            await page_text(url)


@pytest.mark.asyncio
async def test_writer_does_not_ask_the_model_without_sources() -> None:
    def generating(**_: Any) -> AsyncGenerator[Any]:
        raise AssertionError("There is nothing to write about")

    async with _scope(GenerativeModel(generating=generating)):
        parts = [
            part
            async for part in writer_agent.call(input="<url>https://news.example/missing</url>")
        ]

    draft: MultimodalContent = MultimodalContent.of(*parts)
    assert "<title>Invalid source</title>" in draft.to_str()
    assert render_press_review(draft) == ""


@pytest.mark.asyncio
async def test_press_review_is_prepared_by_all_agents() -> None:
    def call(tool: str, message: str) -> ModelToolRequest:
        return ModelToolRequest.of(f"{tool}-1", tool=tool, arguments={"message": message})

    # what each agent answers with, one after another - recognized by its instructions
    script: dict[str, list[ModelToolRequest | TextContent]] = {
        "Manage press review": [
            call("agent_curator_send", "moon"),
            # refused, the manager is told to pass the sources
            ModelToolRequest.of(
                "write-1", tool="write_article", arguments={"topic": "Moon landing", "sources": []}
            ),
            ModelToolRequest.of(
                "write-2",
                tool="write_article",
                arguments={
                    "topic": "Moon landing",
                    "sources": [
                        {"url": ARTICLE_URL, "published_at": "2026-06-23"},
                        {"url": "https://news.example/missing", "published_at": "unknown"},
                    ],
                },
            ),
            call("agent_chief_editor_handover", DRAFT),
        ],
        "Prepare and group": [call("agent_searcher_send", "moon"), TextContent.of(SOURCES)],
        "Search for recent": [
            ModelToolRequest.of("search-1", tool="search_news", arguments={"topic": "moon"})
        ],
        "Prepare an article": [TextContent.of(DRAFT)],
        "Review all prepared": [TextContent.of(f"<selected_articles>{DRAFT}</selected_articles>")],
    }
    contexts: dict[str, str] = {}

    async def generating(*, instructions: str, context: Any, **_: Any) -> AsyncGenerator[Any]:
        agent: str = next(agent for agent in script if agent in instructions)
        contexts[agent] = str(context)
        yield script[agent].pop(0)

    async with _scope(GenerativeModel(generating=generating)):
        parts = [part async for part in manager_agent.call(input="Review news about the moon")]

    assert render_press_review(MultimodalContent.of(*parts)) == (
        f"## Moon landing\n- 2026-06-23 | {ARTICLE_URL}\n\nIt has landed."
    )
    assert not any(script.values())
    assert "<published_at>2026-06-23</published_at>" in contexts["Prepare and group"]
    assert "The probe has landed" in contexts["Prepare an article"]
    assert "<published_at>2026-06-23</published_at>" in contexts["Prepare an article"]
    assert "At least one source is required" in contexts["Manage press review"]
