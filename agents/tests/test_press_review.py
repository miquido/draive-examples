"""The whole team runs here - only the model, the web and Tavily are replaced in the scope."""

import json
import sys
from collections.abc import AsyncGenerator, Callable, Mapping
from functools import partial
from runpy import run_module
from typing import Any

import pytest
from draive import (
    GenerativeModel,
    HTTPClient,
    HTTPResponse,
    ModelInput,
    ModelToolRequest,
    MultimodalContent,
    TextContent,
    ValidationError,
    ctx,
)

from features.agents import (
    PressReviewRequest,
    manager_agent,
    press_review_articles,
    render_press_review,
    writer_agent,
)
from features.tools import PageUnavailable, page_text, search_news
from integrations.tavily import TavilyConfig, tavily

ARTICLE_URL = "https://news.example/story?id=1&page=2"
ARTICLE_TEXT = "The probe has landed on the far side of the moon. " * 10
EXTRACTED_TEXT = "Tavily has read about the landing. " * 10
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


def _html(body: str) -> HTTPResponse:
    return HTTPResponse(
        status_code=200,
        headers={"content-type": "text/html"},
        body=f"<html><head><title>Moon landing</title></head>{body}</html>".encode(),
    )


def _redirect(location: str) -> HTTPResponse:
    return HTTPResponse(status_code=302, headers={"location": location}, body=b"")


ARTICLE_PAGE = _html(
    "<body><nav>Menu</nav><article class='article-header'>"
    f"<p>{ARTICLE_TEXT}</p><div class='ad-slot'>Buy now!</div></article></body>"
)


async def _web(
    pages: Mapping[str, HTTPResponse], method: str, /, *, url: str, **extra: Any
) -> HTTPResponse:
    assert not extra["follow_redirects"], "The client does not check where redirects lead"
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
            return _json({"results": [{"raw_content": EXTRACTED_TEXT}], "failed_results": []})

        case _:
            return pages.get(url, HTTPResponse(status_code=404, headers={}, body=b""))


def _json(content: Mapping[str, Any]) -> HTTPResponse:
    return HTTPResponse(status_code=200, headers={}, body=json.dumps(content).encode())


def _scope(
    model: GenerativeModel | None = None, pages: Mapping[str, HTTPResponse] | None = None
) -> Any:
    return ctx.scope(
        "test",
        *((model,) if model is not None else ()),
        HTTPClient(requesting=partial(_web, pages or {ARTICLE_URL: ARTICLE_PAGE})),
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
    "body",
    (
        f"<body class='right-sidebar'><p>{ARTICLE_TEXT}</p></body>",
        "<body><div class='has-related'>"
        f"<article><p>{ARTICLE_TEXT}</p><div class='related'>More</div></article></div></body>",
        "<body><noscript>Please enable JavaScript</noscript><script src='/recaptcha.js'></script>"
        f"<article><p>{ARTICLE_TEXT}</p></article></body>",
    ),
    ids=("noise class of the body", "noise class of a wrapper", "noscript and captcha script"),
)
async def test_page_text_keeps_the_article(body: str) -> None:
    async with _scope(pages={ARTICLE_URL: _html(body)}):
        assert await page_text(ARTICLE_URL) == ARTICLE_TEXT.strip()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "body",
    (
        "<body><p>Loading the story</p></body>",
        f"<body><h1>Verify you are human</h1><p>{'We check your browser. ' * 10}</p></body>",
    ),
    ids=("short page", "block page"),
)
async def test_page_text_is_extracted_by_tavily_when_the_page_has_none(body: str) -> None:
    async with _scope(pages={ARTICLE_URL: _html(body)}):
        assert await page_text(ARTICLE_URL) == EXTRACTED_TEXT.strip()


@pytest.mark.asyncio
@pytest.mark.parametrize("status", (401, 403, 429))
async def test_page_text_respects_a_refusal(status: int) -> None:
    refusal: HTTPResponse = HTTPResponse(status_code=status, headers={}, body=b"")
    async with _scope(pages={ARTICLE_URL: refusal}):
        with pytest.raises(PageUnavailable, match=str(status)):
            await page_text(ARTICLE_URL)


@pytest.mark.asyncio
async def test_page_text_follows_public_redirects() -> None:
    async with _scope(
        pages={
            "https://news.example/old": _redirect("/moved"),
            "https://news.example/moved": _redirect(ARTICLE_URL),
            ARTICLE_URL: ARTICLE_PAGE,
        }
    ):
        assert await page_text("https://news.example/old") == ARTICLE_TEXT.strip()


@pytest.mark.asyncio
async def test_page_text_refuses_a_redirect_to_an_address_which_is_not_public() -> None:
    private: str = "http://169.254.169.254/"
    async with _scope(pages={ARTICLE_URL: _redirect(private), private: ARTICLE_PAGE}):
        with pytest.raises(PageUnavailable, match="public"):
            await page_text(ARTICLE_URL)


@pytest.mark.asyncio
@pytest.mark.parametrize("location", (ARTICLE_URL, "http://[malformed"))
async def test_page_text_leaves_broken_redirects_to_tavily(location: str) -> None:
    async with _scope(pages={ARTICLE_URL: _redirect(location)}):
        assert await page_text(ARTICLE_URL) == EXTRACTED_TEXT.strip()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    (
        "http://127.0.0.1/",
        "http://[::1]/",
        "http://10.0.0.1/",
        "http://localhost./",
        "http://127.1/",
        "http://2130706433/",
        "http://0x7f000001/",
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
    assert not press_review_articles(draft)


@pytest.mark.asyncio
async def test_press_review_is_prepared_by_all_agents() -> None:
    def call(tool: str, message: str) -> ModelToolRequest:
        return ModelToolRequest.of(f"{tool}-1", tool=tool, arguments={"message": message})

    def handover(context: Any) -> ModelToolRequest:
        # the draft as the manager got it from the writer
        result: ModelInput = context[-1]
        return call("agent_chief_editor_handover", result.tool_responses[0].content.to_str())

    # what each agent answers with, one after another - recognized by its instructions
    script: dict[str, list[ModelToolRequest | TextContent | Callable[[Any], ModelToolRequest]]] = {
        "Manage press review": [
            call("agent_curator_send", "moon"),
            # refused, the manager is told to pass the sources
            ModelToolRequest.of(
                "write-1",
                tool="write_article",
                arguments={"topic": "Moon landing", "words": 250, "sources": []},
            ),
            ModelToolRequest.of(
                "write-2",
                tool="write_article",
                arguments={
                    "topic": "Moon landing",
                    "words": 250,
                    "sources": [
                        {"url": ARTICLE_URL, "published_at": "2026-06-23"},
                        {"url": "https://news.example/missing", "published_at": "unknown"},
                    ],
                },
            ),
            handover,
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
        answer = script[agent].pop(0)
        yield answer(context) if callable(answer) else answer

    async with _scope(GenerativeModel(generating=generating)):
        parts = [part async for part in manager_agent.call(input="Review news about the moon")]

    assert render_press_review(press_review_articles(MultimodalContent.of(*parts))) == (
        f"## Moon landing\n- 2026-06-23 | {ARTICLE_URL}\n\nIt has landed."
    )
    assert not any(script.values())
    assert "<published_at>2026-06-23</published_at>" in contexts["Prepare and group"]
    assert "The probe has landed" in contexts["Prepare an article"]
    assert "<published_at>2026-06-23</published_at>" in contexts["Prepare an article"]
    assert "<word_budget>250</word_budget>" in contexts["Prepare an article"]
    assert "<word_count>3</word_count>" in contexts["Review all prepared"]
    assert "At least one source is required" in contexts["Manage press review"]


@pytest.mark.parametrize(
    "repeated",
    (
        ARTICLE_URL,
        ARTICLE_URL.replace("&", "&amp;"),
        f"<url>{ARTICLE_URL}</url><published_at>2026-06-23</published_at>",
    ),
)
def test_sources_repeated_within_the_text_are_left_out(repeated: str) -> None:
    draft = DRAFT.replace("It has landed.", f"It has landed. <source>{repeated}</source>")

    assert _rendered(draft).endswith("\n\nIt has landed.")


def test_sources_which_are_not_listed_stay_in_the_text() -> None:
    body: str = "It has landed. <source>https://news.example/other</source>, <source>NASA</source>"

    assert _rendered(DRAFT.replace("It has landed.", body)).endswith(f"\n\n{body}")


def test_press_review_is_the_last_selection_as_it_was_written() -> None:
    draft = DRAFT.replace("Moon landing", "## Moon &amp;\n landing").replace("2026-06-23", "")
    selected = f"<selected_articles>{DRAFT}</selected_articles> or <selected_articles>{draft}"
    invalid = "<article><title>Invalid source</title><body>None</body></article>"

    assert _rendered(f"{selected}{invalid}{DRAFT}</selected_articles> done") == (
        f"## Moon &amp; landing\n- unknown | {ARTICLE_URL}\n\nIt has landed.\n\n---\n\n"
        f"## Moon landing\n- 2026-06-23 | {ARTICLE_URL}\n\nIt has landed."
    )


def _rendered(text: str) -> str:
    return render_press_review(press_review_articles(MultimodalContent.of(text)))


@pytest.mark.parametrize(
    "wrong",
    (
        {"subject": " "},
        {"subject": "m" * 501},
        {"days_back": 0},
        {"days_back": 366},
        {"articles_target": -1},
        {"articles_target": 21},
    ),
)
def test_press_review_can_not_be_requested_without_sense(wrong: Mapping[str, Any]) -> None:
    with pytest.raises(ValidationError):
        PressReviewRequest(**{"subject": "moon", **wrong})


@pytest.mark.parametrize(
    ("arguments", "message"),
    (
        (("--subject", " "), "Subject must have from 1 to 500 characters"),
        (("--subject", "moon", "--days-back", "0"), "Days back must be from 1 to 365"),
        (("--subject", "moon", "--articles-target", "-1"), "Articles target must be from 1 to 20"),
    ),
)
def test_command_line_tells_what_is_wrong(
    arguments: tuple[str, ...],
    message: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "argv", ["example", *arguments])
    with pytest.raises(SystemExit) as exited:
        run_module("example")

    assert exited.value.code == 2
    assert capsys.readouterr().err.endswith(f"error: {message}\n")
