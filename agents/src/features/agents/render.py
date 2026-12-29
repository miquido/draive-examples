import re
from collections.abc import Sequence
from typing import Final
from xml.sax.saxutils import unescape  # nosec: B406

from draive import MultimodalContent

__all__ = (
    "press_review_articles",
    "render_press_review",
)


# models happen to repeat the sources within the text, they are listed above it already
_CITATION: Final[re.Pattern[str]] = re.compile(r"\s*<source>.*?</source>", re.DOTALL)


def render_press_review(content: MultimodalContent) -> str:
    """Markdown of the articles selected by the chief editor, empty when there is none."""
    return "\n\n---\n\n".join(press_review_articles(content))


def press_review_articles(content: MultimodalContent) -> Sequence[str]:
    """Markdown of each article selected by the chief editor."""
    # when the manager called chief editor more than once the last selection is the final one
    selections = content.tags("selected_articles")
    articles = (selections[-1].content if selections else content).tags("article")
    return tuple(rendered for article in articles if (rendered := _rendered(article.content)))


def _rendered(article: MultimodalContent) -> str | None:
    # a single line without heading marks of its own
    title: str = " ".join(_tag_text(article, "title").split()).lstrip("# ")
    body: str = _CITATION.sub("", _tag_text(article, "body")).strip()
    if not title or title.casefold().startswith("invalid source") or not body:
        return None

    sources: str = "".join(
        f"- {_tag_text(source.content, 'published_at') or 'unknown'} | {unescape(url)}\n"
        for source in article.tags("source")
        if (url := _tag_text(source.content, "url"))
    )
    return f"## {title}\n{sources}\n{body}"


def _tag_text(content: MultimodalContent, name: str) -> str:
    tag = content.tag(name)
    return tag.content.to_str().strip() if tag is not None else ""
