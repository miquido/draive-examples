"""What agents write to each other, taken apart.

Models are asked for the tags, but nothing makes them keep to the structure. Whatever is not
recognized stays as plain text, in its place - nothing is dropped. Texts are kept as they were
written, use `decoded` to show them. All of it takes time linear to the length of the text, as it
may be a page fetched from anywhere.
"""

import re
from collections.abc import Iterator, MutableSequence, MutableSet, Sequence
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
    "decoded",
    "read",
    "taken",
)


class Plain(State):
    text: str


class Fields(State):
    """Names and values, i.e. constraints of a request."""

    values: Sequence[tuple[str, str]]


class Source(State):
    url: str
    title: str | None = None
    published_at: str | None = None
    publisher: str | None = None
    description: str | None = None


class Sources(State):
    sources: Sequence[Source]


class Topic(State):
    """Sources grouped by the curator."""

    description: str | None
    rest: str  # to be read as well - sources and what else came with it


class Draft(State):
    """An article of a writer or one selected by the chief editor."""

    title: str | None
    body: str | None
    rest: str  # to be read as well - sources and what else came with it


class Page(State):
    """A fetched source, its text is not escaped."""

    url: str | None
    text: str


type Block = Plain | Fields | Sources | Topic | Draft | Page


_OPENING: Final[re.Pattern[str]] = re.compile(
    r"<(article|topic|source|request|content)(\s[^<>]*+)?>"
)
# tags told in a sentence are a part of it, unlike those next to other ones or to the end of a line
_BEFORE: Final[str] = r"(?<![^>\n])[ \t]*+"
_AFTER: Final[str] = r"(?=\s*+(?:<|\Z)|[ \t]*+[\r\n])"
# only hold what is read on its own
_WRAPPER: Final[re.Pattern[str]] = re.compile(
    rf"{_BEFORE}</?(?:topics|sources|used_sources|selected_articles|news|fetched_sources)"
    rf"(?:\s[^<>]*+)?>{_AFTER}"
)
_FIELD: Final[re.Pattern[str]] = re.compile(rf"{_BEFORE}<(\w++)>([^<]*+)</\1>{_AFTER}")
_URL: Final[re.Pattern[str]] = re.compile(r"""url=(?:"([^"]*+)"|'([^']*+)')""")
_ENTITY: Final[re.Pattern[str]] = re.compile(r"&#?\w{1,32};")


def read(text: str, /) -> Sequence[Block]:
    blocks: MutableSequence[Block] = []
    for block in _blocks(text):
        match block, blocks:
            case Sources(sources=more), [*_, Sources(sources=sources)]:
                blocks[-1] = Sources(sources=(*sources, *more))

            case _:
                blocks.append(block)

    return tuple(blocks)


def decoded(text: str, /) -> str:
    """The text without entities, only complete ones - `&copy=1` is a part of an address."""
    return _ENTITY.sub(lambda entity: unescape(entity[0]), text)


def taken(text: str, name: str, /) -> tuple[str | None, str]:
    """Content of the first such element, None when there is none, and the text without it."""
    start, _, rest = text.partition(f"<{name}>")
    content, closing, end = rest.partition(f"</{name}>")
    return (content.strip(), start + end) if closing else (None, text)


def _blocks(text: str, /) -> Iterator[Block]:
    position: int = 0  # up to which it was read
    searched: int = 0
    unclosed: MutableSet[str] = set()  # not looked for again, that would take quadratic time
    while (opening := _OPENING.search(text, searched)) is not None:
        name: str = opening[1]
        searched = opening.end()
        end: int = -1 if name in unclosed else text.find(f"</{name}>", searched)
        if end < 0:
            unclosed.add(name)
            continue

        yield from _between(text[position : opening.start()])
        yield from _element(name, opening[2] or "", text[searched:end])
        position = searched = end + len(f"</{name}>")

    yield from _between(text[position:])


def _between(text: str, /) -> Iterator[Block]:
    text = _WRAPPER.sub("\n", text)
    fields: Sequence[tuple[str, str]] = tuple(
        (name, value.strip()) for name, value in _FIELD.findall(text)
    )
    if rest := _FIELD.sub("", text).strip():
        yield Plain(text=rest)

    if fields:
        yield Fields(values=fields)


def _element(name: str, attributes: str, text: str, /) -> Iterator[Block]:
    match name:
        case "content":
            url: re.Match[str] | None = _URL.search(attributes)
            yield Page(url=decoded(url[1] or url[2] or "") if url else None, text=text.strip())

        case "source":
            yield from _source(text)

        case "article" if "<body>" not in text and "<url>" in text:  # found by a search
            yield from _source(text)

        case "article":
            body, text = taken(text, "body")
            title, text = taken(text, "title")
            yield Draft(title=title, body=body, rest=text)

        case "topic" if "<" in text:
            description, text = taken(text, "description")
            yield Topic(description=description, rest=text)

        case _:
            yield from _between(text)


def _source(text: str, /) -> Iterator[Block]:
    url, rest = taken(text, "url")
    if not url:  # models happen to put just the address there
        yield from _between(text)
        return

    title, rest = taken(rest, "title")
    published_at, rest = taken(rest, "published_at")
    publisher, rest = taken(rest, "publisher")
    description, rest = taken(rest, "description")
    yield Sources(
        sources=(
            Source(
                url=decoded(url),
                title=title,
                published_at=published_at,
                publisher=publisher,
                description=description,
            ),
        )
    )
    yield from _between(rest)
