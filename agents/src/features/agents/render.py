import re
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from typing import Final

from draive import MultimodalContent, State

from features.agents.reading import Draft, Source, Sources, decoded, read, taken

__all__ = (
    "PressReviewArticle",
    "press_review_articles",
    "render_press_review",
)


class PressReviewArticle(State):
    """An article fit for a press review, with the title and the body as the agent wrote them."""

    title: str
    sources: Sequence[Source]
    body: str


def press_review_articles(content: MultimodalContent) -> Sequence[PressReviewArticle]:
    """Articles selected by the chief editor, or drafts of a writer without the unusable ones."""
    text: str = content.to_str()
    # when the manager called chief editor more than once the last selection is the final one
    _, opening, selected = text.rpartition("</selected_articles>")[0].rpartition(
        "<selected_articles>"
    )
    return tuple(
        article
        for block in read(selected if opening else text)
        if isinstance(block, Draft) and (article := _article(block)) is not None
    )


def render_press_review(articles: Sequence[PressReviewArticle]) -> str:
    """Markdown of the articles."""
    return "\n\n---\n\n".join(
        f"## {article.title}\n"
        + "".join(
            f"- {source.published_at or 'unknown'} | {source.url}\n" for source in article.sources
        )
        + f"\n{article.body}"
        for article in articles
    )


def _article(draft: Draft) -> PressReviewArticle | None:
    # a single line without heading marks of its own
    title: str = " ".join((draft.title or "").split()).lstrip("# ")
    sources: Sequence[Source] = tuple(
        source
        for block in read(draft.rest)
        if isinstance(block, Sources)
        for source in block.sources
    )
    body: str = _without_sources(draft.body or "", {source.url for source in sources})
    if not title or title.casefold().startswith("invalid source") or not body:
        return None

    return PressReviewArticle(title=title, sources=sources, body=body)


_SOURCE: Final[re.Pattern[str]] = re.compile(
    r"(?<!\s)\s*+<source>((?:[^<]++|<(?!/?source>))*+)</source>"
)


def _without_sources(text: str, listed: AbstractSet[str]) -> str:
    # models happen to repeat the sources within the text, they are listed above it already
    def left(source: re.Match[str]) -> str:
        url: str = decoded(taken(source[1], "url")[0] or source[1].strip())
        return "" if url in listed else source[0]

    return _SOURCE.sub(left, text).strip()
