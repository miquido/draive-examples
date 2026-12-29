import json
import re
from collections.abc import Iterator, Mapping, Sequence
from typing import Final, assert_never

from draive import (
    BasicValue,
    ModelContext,
    ModelInput,
    ModelReasoning,
    ModelToolRequest,
    ModelToolResponse,
    MultimodalContent,
)
from paive import Node, Target, ui
from paive.components import ChatPending, ChatStatus, Term
from paive.markup import MarkupError, Style, htmx

from features.agents import (
    AgentAnswered,
    AgentCall,
    AgentExchange,
    AgentFailed,
    AgentStopped,
    AgentWorking,
)
from features.agents.reading import (
    Block,
    Draft,
    Fields,
    Page,
    Plain,
    Source,
    Sources,
    Topic,
    decoded,
    read,
)
from web.runs import Run
from web.shown import ShownChat, ShownTeam, showing
from web.team import agent_name, call_status, call_time, call_topic, shortened

__all__ = (
    "EXCHANGE_STYLES",
    "TEXT",
    "exchange",
    "exchange_head",
    "exchange_log",
    "head_target",
    "log_target",
    "sources_list",
)

_LONG: Final[int] = 4_000  # characters, longer texts are opened on demand

# stays in the window while the team scrolls, and takes all of it on a phone
_EXCHANGE: Final[Style] = htmx.style(
    position="sticky",
    top="var(--pv-gap)",
    display="flex",
    flex_direction="column",
    gap="0.75rem",
    min_width=0,
    height="calc(100dvh - 7.5rem)",  # what the heading of the page leaves
    padding_inline_start="1rem",
    border_inline_start="1px solid var(--pv-border)",
    background="var(--pv-bg)",
    overflow_wrap="anywhere",
    when={
        " > [role=log]": {
            "display": "flex",
            "flex-direction": "column",
            "gap": "1rem",
            "flex": "1",
            "min-height": 0,
            "max-height": "none",
            "overflow-y": "auto",
            "overscroll-behavior": "contain",
            "scrollbar-gutter": "stable",
            # no frame, as the messages stand on the page
            "padding": 0,
            "background": "none",
            "border-color": "transparent",
        },
        " [role=log] > *": {"flex": "none"},
        " dl": {"grid-template-columns": "max-content minmax(0, 1fr)", "column-gap": "1rem"},
    },
    media={
        "(max-width: 899.98px)": {
            "position": "fixed",
            "inset": 0,
            "z-index": 10,
            "height": "auto",
            "padding": "1rem",
            "border": 0,
        }
    },
)
TEXT: Final[Style] = htmx.style(margin=0, white_space="pre-wrap")
_SOURCES: Final[Style] = htmx.style(
    display="grid",
    gap="0.5rem",
    margin=0,
    padding=0,
    list_style="none",
)

EXCHANGE_STYLES: Final[Sequence[Style]] = (_EXCHANGE, TEXT, _SOURCES)


def head_target(call: AgentCall, /) -> Target:
    return Target(id=f"head-{call.identifier.hex}")


def log_target(call: AgentCall, /) -> Target:
    return Target(id=f"log-{call.identifier.hex}")


def exchange(run: Run, shown: ShownChat, /) -> Node:
    return htmx.aside(
        exchange_head(run, shown),
        exchange_log(run, shown),
        id=f"exchange-{shown.call.identifier.hex}",  # another one starts anew
        aria_label=f"Chat of {agent_name(shown.call)}",
        data={"keep-open": ""},  # what the reader opened, as paive does in what it streams
        css=_EXCHANGE,
    )


def exchange_head(run: Run, shown: ShownChat, /) -> Node:
    call: AgentCall = shown.call
    caller: AgentCall | None = run.call(call.callers)
    return htmx.div(
        ui.section(
            title=agent_name(call),
            description=f"{call_status(call)[0]} · {call_time(call)}",
            actions=ui.hstack(
                ui.button(
                    f"Called by {agent_name(caller)}",
                    showing(run, ShownChat(call=caller)),
                    variant="secondary",
                    size="small",
                )
                if caller is not None
                else None,
                ui.button(
                    "Show readable" if shown.raw else "Show raw",
                    showing(run, shown.updating(raw=not shown.raw)),
                    variant="ghost",
                    size="small",
                ),
                ui.button("Close", showing(run, ShownTeam()), variant="ghost", size="small"),
                gap="small",
                wrap=True,
            ),
        ),
        ui.text(call_topic(run, call), tone="muted"),
        id=head_target(call).id,
    )


def exchange_log(run: Run, shown: ShownChat, /) -> Node:
    label: str = f"Chat of {agent_name(shown.call)}"
    if isinstance(shown.call.status, AgentWorking):
        return ui.chat_log(*_items(run, shown), label=label, id=log_target(shown.call))

    # one which is over is read from its beginning, `chat_log` always opens at the end
    return htmx.div(
        *_items(run, shown),
        id=log_target(shown.call).id,
        role="log",
        aria_label=label,
        tabindex=0,
    )


# --- messages ---


def _items(run: Run, shown: ShownChat, /) -> Iterator[Node]:
    call: AgentCall = shown.call
    key: str = call.identifier.hex
    asked: AgentExchange | None = run.exchange(call)
    # an agent may answer without asking the model
    context: ModelContext = asked.context if asked is not None else (ModelInput.of(call.request),)
    if asked is not None:
        yield ui.chat_step(
            "Instructions",
            # they only describe the tags, there is nothing to read out of them
            htmx.p(asked.instructions, css=TEXT),
            description=_size(asked.instructions),
            id=f"instructions-{key}",
        )

    results: Mapping[str, ModelToolResponse] = {
        response.identifier: response
        for element in context
        if isinstance(element, ModelInput)
        for response in element.tool_responses
    }
    for position, element in enumerate(context):
        for index, block in enumerate(
            element.input if isinstance(element, ModelInput) else element.output
        ):
            identifier: str = f"item-{key}-{position}-{index}"
            match block:
                case ModelToolRequest():
                    yield _tool(run, shown, block, results.get(block.identifier), id=identifier)

                case ModelToolResponse():
                    pass  # shown with its request

                case ModelReasoning(reasoning=reasoning):
                    if not reasoning.to_str().strip():
                        continue  # not every provider tells it

                    yield ui.chat_step(
                        "Reasoning", _content(reasoning, raw=shown.raw), id=identifier
                    )

                case content if isinstance(element, ModelInput):
                    yield from _asked(run, shown, content, id=identifier)

                case content:
                    yield ui.chat_message(
                        _content(content, raw=shown.raw), author=agent_name(call), id=identifier
                    )

    yield from _ending(call, context, raw=shown.raw)


def _asked(
    run: Run,
    shown: ShownChat,
    content: MultimodalContent,
    /,
    *,
    id: str,  # noqa: A002
) -> Iterator[Node]:
    # pages are not what the caller wrote, the writer gets them on its own
    message, tag, pages = content.to_str().partition("<fetched_sources>")
    if message.strip():
        caller: AgentCall | None = run.call(shown.call.callers)
        yield ui.chat_message(
            _written(message, raw=shown.raw),
            author=agent_name(caller) if caller is not None else "You",
            side="outgoing",
            at=shown.call.started,
            id=id,
        )

    if tag:
        yield ui.chat_step(
            "Fetched sources",
            _written(tag + pages, raw=shown.raw),
            description=_size(pages),
            id=f"{id}-pages",
        )


def _ending(call: AgentCall, context: ModelContext, /, *, raw: bool) -> Iterator[Node]:
    key: str = f"ending-{call.identifier.hex}"
    match call.status:
        case AgentWorking():
            yield ui.chat_step(agent_name(call), status=ChatPending(), id=key)

        case AgentAnswered(ended=ended, answer=answer):
            last = context[-1]
            if isinstance(last, ModelInput) or last.contains_tools:
                # not written by the model - results of tools went straight out
                yield ui.chat_message(
                    _content(answer, raw=raw), author=agent_name(call), at=ended, id=key
                )

        case AgentFailed(ended=ended):
            yield ui.chat_notice(
                "It failed, the log of the server tells why.", tone="error", at=ended, id=key
            )

        case AgentStopped(ended=ended):
            yield ui.chat_notice(
                "It was stopped before it answered.", tone="warning", at=ended, id=key
            )


def _tool(
    run: Run,
    shown: ShownChat,
    request: ModelToolRequest,
    response: ModelToolResponse | None,
    /,
    *,
    id: str,  # noqa: A002
) -> Node:
    called: AgentCall | None = next(
        (
            call
            for call in run.calls
            if call.requested == request.identifier and run.call(call.callers) == shown.call
        ),
        None,
    )
    result: MultimodalContent | None = _result(shown.call, request, response, called)
    return ui.chat_step(
        agent_name(called) if called is not None else request.tool.strip() or "Unnamed tool",
        htmx.div(
            ui.button(
                f"Open the chat of {agent_name(called)}",
                showing(run, ShownChat(call=called)),
                variant="secondary",
                size="small",
            )
        )
        if called is not None
        else None,
        ui.heading("Arguments", level=4),
        _arguments(request.arguments, raw=shown.raw),
        ui.heading("Result", level=4) if result is not None else None,
        _content(result, raw=shown.raw) if result is not None else None,
        description=call_topic(run, called) if called is not None else _summary(request.arguments),
        status=_tool_status(shown.call, response, called),
        id=id,
    )


def _result(
    call: AgentCall,
    request: ModelToolRequest,
    response: ModelToolResponse | None,
    called: AgentCall | None,
    /,
) -> MultimodalContent | None:
    if response is not None:
        return response.content

    match call.status:
        case AgentAnswered(answer=answer):
            # it went straight out and was not given to the model, its parts name the request
            return MultimodalContent.of(
                *(
                    part
                    for part in answer.parts
                    if part.meta.get_str("request", default="") == request.identifier
                )
            )

        case _ if called is not None and isinstance(called.status, AgentAnswered):
            return called.status.answer  # given to the model together with those still awaited

        case _:
            return None


def _tool_status(
    call: AgentCall,
    response: ModelToolResponse | None,
    called: AgentCall | None,
    /,
) -> ChatStatus | ChatPending:
    if response is not None and response.status != "success":
        return ChatStatus(text="Failed", tone="error")

    if response is not None:
        return ChatStatus(text="Done", tone="success")

    # the one which was called may be ahead of the one which called it
    match called.status if called is not None else call.status:
        case AgentWorking():
            return ChatPending()

        case AgentAnswered():
            return ChatStatus(text="Done", tone="success")

        case AgentFailed():
            return ChatStatus(text="Failed", tone="error")

        case AgentStopped():
            return ChatStatus(text="Stopped", tone="warning")


def _summary(arguments: Mapping[str, BasicValue], /) -> str | None:
    # the rest is told when it is opened
    text: str = ", ".join(
        str(value) for value in arguments.values() if isinstance(value, str | int | float)
    ).strip()
    return shortened(text, limit=100) or None


# --- what they say ---


def _arguments(arguments: Mapping[str, BasicValue], /, *, raw: bool) -> Node:
    if raw:
        return ui.json_block(dict(arguments), label="Arguments")

    return ui.key_values(
        *(Term(name=_field_name(name), value=_value(value)) for name, value in arguments.items())
    )


def _field_name(name: str, /) -> str:
    return name.replace("_", " ").strip().capitalize()


def _value(value: BasicValue, /) -> Node:
    match value:
        case str():
            return _written(value, raw=False)

        case [*items] if items and all(
            isinstance(item, Mapping) and {"url"} <= item.keys() <= {"url", "published_at"}
            for item in items
        ):
            return sources_list(
                [
                    Source(
                        url=str(item["url"]),
                        published_at=str(published_at)
                        if (published_at := item.get("published_at")) is not None
                        else None,
                    )
                    for item in items
                    if isinstance(item, Mapping)
                ]
            )

        case _:
            return _plain(json.dumps(value, ensure_ascii=False))


def _content(content: MultimodalContent, /, *, raw: bool) -> Node:
    return _written(content.to_str(), raw=raw)


def _written(text: str, /, *, raw: bool) -> Node:
    if raw:
        return ui.code_block(text, label=f"Exact text, {_size(text)}")

    return ui.vstack(*(_block(block) for block in read(text)), gap="small")


def _block(block: Block, /) -> Node:
    match block:
        case Plain(text=text):
            return _plain(decoded(text))

        case Fields(values=values):
            return ui.key_values(
                *(Term(name=_field_name(name), value=decoded(value)) for name, value in values)
            )

        case Sources(sources=sources):
            return sources_list(sources)

        case Topic(description=description, rest=rest):
            return ui.vstack(
                ui.heading(decoded(description or "Topic"), level=4),
                _written(rest, raw=False),
                gap="small",
            )

        case Draft(title=title, body=body, rest=rest):
            return ui.vstack(
                ui.heading(decoded(title or "Untitled"), level=4),
                _written(rest, raw=False),
                _plain(decoded(body or "")),
                gap="small",
            )

        case Page(url=url, text=text):
            return ui.disclosure(
                f"{(url or '').strip() or 'Page'} · {_size(text)}",
                _link(url, url) if url else None,
                htmx.p(text, css=TEXT),
            )

        case _:
            assert_never(block)


def _plain(text: str, /) -> Node:
    content: Node = htmx.p(text, css=TEXT)
    if len(text) <= _LONG:
        return content

    return ui.disclosure(f"{shortened(text.strip(), limit=100)} · {_size(text)}", content)


# search engines leave it in titles of what they find
_INLINE_MARKUP: Final[re.Pattern[str]] = re.compile(
    r"</?(?:a|b|br|em|font|i|mark|small|span|strong|sub|sup|u)(?:\s[^<>]*+)?/?>", re.IGNORECASE
)


def sources_list(sources: Sequence[Source], /) -> Node:
    return htmx.ul(*(_source(source) for source in sources), css=_SOURCES)


def _source(source: Source, /) -> Node:
    title: str = _INLINE_MARKUP.sub("", decoded(source.title or "")).strip()
    details: str = " · ".join(part for part in (source.published_at, source.publisher) if part)
    return htmx.li(
        _link(title or source.url, source.url),
        htmx.div(ui.text(decoded(details), tone="muted", size="small", inline=True))
        if details
        else None,
        _plain(decoded(source.description)) if source.description else None,
    )


def _link(label: str, url: str, /) -> Node:
    if url.startswith(("https://", "http://")):
        try:
            return ui.link(label, href=url, external=True)

        except MarkupError:
            pass  # models write addresses as well

    return htmx.span(label if label == url else f"{label} ({url})")


def _size(text: str, /) -> str:
    return f"{len(text):,} characters"
