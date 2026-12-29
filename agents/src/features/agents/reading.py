"""What agents write to each other, taken apart for people to read.

Models are asked for the tags, but nothing makes them keep to the structure. Whatever is not
recognized stays as plain text, in its place - nothing is dropped.
"""

import re
from collections.abc import Iterator, MutableSequence, Sequence
from html import unescape
from typing import Final

from draive import State

__all__ = (
    "Block",
    "Draft",
    "Fields",
    "Page",
    "Plain",
    "Source",
    "Sources",
    "Topic",
    "read",
)


class Plain(State):
    text: str


class Fields(State):
    """Names and values, i.e. constraints of a request."""

    values: Sequence[tuple[str, str]]


class Source(State):
    url: str
    title: str = ""
    published_at: str = ""
    publisher: str = ""
    description: str = ""


class Sources(State):
    sources: Sequence[Source]


class Topic(State):
    """Sources grouped by the curator."""

    description: str
    rest: str  # to be read as well - sources and what else came with it


class Draft(State):
    """An article of a writer or one selected by the chief editor."""

    title: str
    body: str
    rest: str  # to be read as well - sources and what else came with it


class Page(State):
    """A fetched source."""

    url: str
    text: str


type Block = Plain | Fields | Sources | Topic | Draft | Page


_ELEMENT: Final[re.Pattern[str]] = re.compile(
    r"<(article|topic|source|request|content)(\s[^>]*)?>(.*?)</\1>", re.DOTALL
)
# only hold what is read on its own, unlike the same tags told in a sentence
_WRAPPER: Final[re.Pattern[str]] = re.compile(
    r"(?<![^>\n])[ \t]*"
    r"</?(?:topics|sources|used_sources|selected_articles|news|fetched_sources)(?:\s[^>]*)?>"
    r"(?=\s*(?:<|\Z)|[ \t]*[\r\n])"
)
_FIELD: Final[re.Pattern[str]] = re.compile(r"<(\w+)>([^<]*)</\1>")
_URL: Final[re.Pattern[str]] = re.compile(r"""url=(?:"([^"]*)"|'([^']*)')""")


def read(text: str, /) -> Sequence[Block]:
    blocks: MutableSequence[Block] = []
    for block in _blocks(text):
        match block, blocks:
            case Sources(sources=more), [*_, Sources(sources=sources)]:
                blocks[-1] = Sources(sources=(*sources, *more))

            case _:
                blocks.append(block)

    return tuple(blocks)


def _blocks(text: str, /) -> Iterator[Block]:
    position: int = 0
    for element in _ELEMENT.finditer(text):
        yield from _between(text[position : element.start()])
        yield from _element(element[1], element[2] or "", element[3])
        position = element.end()

    yield from _between(text[position:])


def _between(text: str, /) -> Iterator[Block]:
    text = _WRAPPER.sub("\n", text)
    fields: Sequence[tuple[str, str]] = tuple(
        (name.replace("_", " ").capitalize(), unescape(value.strip()))
        for name, value in _FIELD.findall(text)
    )
    if rest := unescape(_FIELD.sub("", text)).strip():
        yield Plain(text=rest)

    if fields:
        yield Fields(values=fields)


def _element(name: str, attributes: str, text: str, /) -> Iterator[Block]:
    match name:
        case "content":  # a page is not escaped, unlike what is put together of fields
            url: re.Match[str] | None = _URL.search(attributes)
            yield Page(url=unescape(url[1] or url[2] or "") if url else "", text=text.strip())

        case "source":
            yield from _source(text)

        case "article" if "<body>" not in text and "<url>" in text:  # found by a search
            yield from _source(text)

        case "article":
            title, text = _taken(text, "title")
            body, text = _taken(text, "body")
            yield Draft(title=title, body=body, rest=text)

        case "topic" if "<" in text:
            description, text = _taken(text, "description")
            yield Topic(description=description, rest=text)

        case _:
            yield from _between(text)


def _source(text: str, /) -> Iterator[Block]:
    url, rest = _taken(text, "url")
    title, rest = _taken(rest, "title")
    published_at, rest = _taken(rest, "published_at")
    publisher, rest = _taken(rest, "publisher")
    description, rest = _taken(rest, "description")
    if not url:  # models happen to put just the address there
        yield from _between(text)
        return

    yield Sources(
        sources=(
            Source(
                url=url,
                title=title,
                published_at=published_at,
                publisher=publisher,
                description=description,
            ),
        )
    )
    yield from _between(rest)


def _taken(text: str, name: str, /) -> tuple[str, str]:
    """Content of the first such element and the text without it."""
    start, opening, rest = text.partition(f"<{name}>")
    content, closing, end = rest.partition(f"</{name}>")
    return (unescape(content.strip()), start + end) if opening and closing else ("", text)
