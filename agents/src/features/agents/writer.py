from collections.abc import AsyncGenerator, Sequence
from contextlib import aclosing
from typing import Annotated
from xml.sax.saxutils import escape, quoteattr, unescape  # nosec: B406

from draive import (
    Agent,
    Description,
    ModelInput,
    MultimodalContent,
    MultimodalContentPart,
    MultimodalTag,
    ProcessingEvent,
    State,
    Step,
    StepState,
    TextContent,
    ToolOutputChunk,
    Verifier,
    ctx,
    execute_concurrently,
    step,
    tool,
)

from features.agents.activity import observed
from features.tools import PageUnavailable, page_text

__all__ = (
    "write_article",
    "writer_agent",
)

WRITER_INSTRUCTIONS = """
<goal>
Prepare an article in requested topic, grounded in available sources.
</goal>

<context>
Sources have already been fetched for you and their contents are provided in a `<fetched_sources>`\
 block, where each `<content url="...">...</content>` entry holds the extracted source content.
Only successfully fetched sources appear there; failed fetches are omitted, so the block may hold\
 fewer sources than the topic listed, or be empty.
</context>

<process>
- Read the requested topic, its source metadata, and the fetched source content.
- Prepare one concise article on the requested topic, based solely on the fetched source content.
</process>

<rules>
- Use only the fetched source content. Every claim, figure, statistic, quote, name and date in the\
 article MUST appear in that content.
- Never invent, infer or extrapolate. Do not add background, context or detail that the fetched\
 sources do not state, even when it seems plausible or well-known.
- Cite every source whose content you actually used. When two or more sources were fetched\
 successfully, use and cite at least two of them.
- Preserve exact URLs for all used sources. Copy each `<published_at>` value verbatim from the\
 topic's source metadata; never reformat, change the year, or read a date off the page body.
- Write the body in about `<word_budget>` words and never exceed that number.
- If `<fetched_sources>` contains no usable source content, do not write an article: return a\
 single article whose `<title>` is exactly `Invalid source` and whose `<body>` is empty.
</rules>

<output>
Return your article using the following structure:
```
<article>
<used_sources>
<source>
<url>[exact URL]</url>
<published_at>[YYYY-MM-DD or unknown]</published_at>
</source>
...
</used_sources>
<title>[plain text title]</title>
<body>[plain text body]</body>
</article>
```
Do not add anything outside this structure.
</output>
""".strip()

# A cushion above the minimum of two, in case some fail. They are fetched concurrently, so more of
# them does not take longer.
_MAX_SOURCES = 5

# Written without the model when there is no source to ground an article in - it would make one up.
# The same as what the model is asked for then, so the chief editor and rendering drop both alike.
_INVALID_SOURCE_ARTICLE = """
<article>
<used_sources>
</used_sources>
<title>Invalid source</title>
<body></body>
</article>
""".strip()


class FetchedSources(State):
    """Artifact marking that the context has sources to write from."""


@step
async def _fetch_sources(state: StepState) -> StepState:
    topic: MultimodalContent = MultimodalContent.of(
        *(element.content for element in state.context if isinstance(element, ModelInput))
    )
    # each once, the first ones are those which the curator preferred
    urls: Sequence[str] = tuple(
        dict.fromkeys(unescape(tag.content.to_str().strip()) for tag in topic.tags("url"))
    )[:_MAX_SOURCES]
    results: Sequence[str | Exception] = await execute_concurrently(
        page_text,
        urls,
        concurrent_tasks=_MAX_SOURCES,
        return_exceptions=True,
    )

    fetched: dict[str, str] = {}
    for url, result in zip(urls, results, strict=True):
        match result:
            case str():
                fetched[url] = result

            case PageUnavailable():
                ctx.log_warning(f"Skipping source {url}: {result}")

            case _:  # a defect, not a missing page
                raise result

    if not fetched:
        return state

    contents: str = "\n".join(
        f"<content url={quoteattr(url)}>{text}</content>" for url, text in fetched.items()
    )
    return state.appending_context(
        ModelInput.of(
            MultimodalContent.of(f"<fetched_sources>\n{contents}\n</fetched_sources>"),
        )
    ).updating_artifacts(FetchedSources())


async def _has_sources(state: StepState) -> bool:
    return state.get(FetchedSources) is not None


writer_agent = observed(
    Agent.steps(
        _fetch_sources,
        Step.generating_completion(instructions=WRITER_INSTRUCTIONS).with_condition(
            _has_sources,
            alternative=Step.appending_output(_INVALID_SOURCE_ARTICLE, emitting=True),
        ),
        agent="writer",
        description="Fetches sources and prepares a structured article draft",
    )
)


class ArticleSource(State, serializable=True):
    url: Annotated[str, Description("Exact URL of the source, as provided by the curator")]
    published_at: Annotated[str, Description("YYYY-MM-DD or unknown, as provided by the curator")]


def _verify_sources(value: Sequence[ArticleSource]) -> Sequence[ArticleSource]:
    if not value:
        raise ValueError("At least one source is required")

    return value


# Instead of `writer_agent.as_tool()`, which takes a plain message - the manager happened to only
# name a topic group there, leaving the writer without sources. Arguments can't be left out.
@tool(description="Request an article draft from the writer, which knows only what is passed here")
async def write_article(
    topic: Annotated[str, "Topic and angle of the article, with other notes"],
    words: Annotated[int, "Word budget of the article body"],
    sources: Annotated[
        Sequence[ArticleSource],
        Description("All sources of the topic group, the most relevant first"),
        Verifier(_verify_sources),
    ],
) -> AsyncGenerator[ToolOutputChunk]:
    listed: str = "\n".join(
        f"<source><url>{escape(source.url)}</url>"
        f"<published_at>{escape(source.published_at)}</published_at></source>"
        for source in sources
    )
    parts: list[MultimodalContentPart] = []
    async with aclosing(
        writer_agent.call(
            input=(
                f"{escape(topic)}\n<word_budget>{words}</word_budget>\n"
                f"<sources>\n{listed}\n</sources>"
            )
        )
    ) as chunks:
        async for chunk in chunks:
            if isinstance(chunk, ProcessingEvent):
                yield chunk

            else:
                parts.append(chunk)

    # counted here, the chief editor needs it to keep the length limit and models miscount
    draft: MultimodalContent = MultimodalContent.of(*parts)
    body: MultimodalTag | None = draft.tag("body")
    word_count: int = len(body.content.to_str().split()) if body is not None else 0
    yield TextContent.of(
        draft.to_str().replace("<title>", f"<word_count>{word_count}</word_count>\n<title>", 1)
    )
