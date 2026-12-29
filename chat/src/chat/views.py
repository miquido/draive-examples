from collections.abc import Iterator, Sequence
from datetime import datetime
from itertools import count
from typing import Final, Literal
from uuid import UUID

from draive import (
    BasicValue,
    ConversationTurn,
    ConversationUserTurn,
    MultimodalContent,
    Paginated,
    ResourceContent,
    State,
    TextContent,
)
from paive import Endpoint, Node, Target, address, ui, view
from paive.components import (
    Action,
    ChatAttachment,
    ChatAttachments,
    ChatPending,
    ChatStatus,
    Option,
    OptionGroup,
    Refresh,
)
from paive.formatting import moment
from paive.markup import InlineScript, Style, Styles, htmx

from chat import routes
from chat.config import MAX_FILE_SIZE, ChatModel
from features.chat import (
    ChatBlock,
    ChatFile,
    ChatMedia,
    ChatReasoning,
    ChatText,
    ChatThread,
    ChatTool,
    answer_blocks,
    content_files,
    file_name,
)

__all__ = (
    "FILES_FIELD",
    "MESSAGE_FIELD",
    "MODEL_FIELD",
    "STYLES",
    "SUGGESTIONS_SCRIPT",
    "THREADS",
    "AnswerItem",
    "Awaited",
    "Ending",
    "StoredTurn",
    "answer",
    "answer_ending",
    "answer_id",
    "answer_item",
    "conversation",
    "conversation_heading",
    "conversation_title",
    "messages",
    "sidebar",
    "sign_in_form",
    "silent",
    "thread_list",
    "unfinished",
    "user_message",
)

THREADS: Final[str] = "threads"  # what is announced when the conversations change
MESSAGE_FIELD: Final[str] = "message"
FILES_FIELD: Final[str] = "attachments"
MODEL_FIELD: Final[str] = "model"

_LOG: Final[Target] = Target(id="conversation")
_COMPOSER: Final[Target] = Target(id="composer")
_MODEL: Final[Target] = Target(id="model")
_MAX_TOOL_RESULT: Final[int] = 4000

# paive has no layout filling the window: the log of a conversation is made to take what the
# paddings of the page, the heading and the composer leave
_SCREEN: Final[Style] = htmx.style(
    display="flex",
    flex_direction="column",
    gap="var(--pv-gap)",
    width="100%",
    max_width="720px",  # as wide as the composer grows
    margin_inline="auto",
    height="calc(100dvh - var(--pv-gap) * 4.25)",
    when={
        " > [role=log]": {
            "flex": "1",
            "min-height": 0,
            "max-height": "none",
            # no frame, messages stand on the page in line with the heading and the composer
            "padding-inline": 0,
            "background": "none",
            "border-color": "transparent",
        },
        # titles come from messages, which may have links longer than a line
        " > :first-child": {"overflow-wrap": "anywhere"},
    },
    media={
        # a narrow page has the button of the menu above
        "(max-width: 899.98px)": {"height": "calc(100dvh - 2.75rem - var(--pv-gap) * 3)"},
    },
)
# shown until the first message is added after it
_WELCOME: Final[Style] = htmx.style(
    margin="auto",
    max_width="100%",
    when={
        ":not(:last-child)": {"display": "none"},
        # suggestions are longer than a phone is wide
        " button": {
            "height": "auto",
            "padding-block": "0.375rem",
            "white-space": "normal",
            "overflow-wrap": "anywhere",
        },
    },
)
_MEDIA: Final[Style] = htmx.style(
    display="block",
    max_width="100%",
    max_height="20rem",
    margin_top="0.5rem",
    border_radius="var(--pv-radius)",
)
_SIDEBAR: Final[Style] = htmx.style(overflow_wrap="anywhere")  # for titles as well
_SIGN_IN: Final[Style] = htmx.style(width="min(24rem, 100%)", margin="15vh auto 0")

STYLES: Final[Styles] = Styles.of(_SCREEN, _WELCOME, _MEDIA, _SIDEBAR, _SIGN_IN)

_SUGGESTIONS: Final[Sequence[str]] = (
    "What is 17.5% of 2480, and what time is it now?",
    "Summarize https://www.python.org/downloads/",
    "Write a Python function to merge two sorted lists",
)
# the composer of paive takes no text from the server, so a suggestion is put there by the page
SUGGESTIONS_SCRIPT: Final[InlineScript] = htmx.inline_script(
    """
document.addEventListener("click", (event) => {
  const suggestion = event.target.closest("[data-suggestion]");
  const composer = document.getElementById("composer");
  if (suggestion && composer) {
    composer.value = suggestion.dataset.suggestion;
    composer.dispatchEvent(new Event("input", { bubbles: true }));
    composer.focus();
  }
});
"""
)


# --- signing in ---


@view(name="sign-in")
def sign_in_form(*, error: str | None = None) -> Node:
    return htmx.div(
        ui.card(
            ui.header_bar("Chat"),
            ui.form(
                ui.field(
                    "Password",
                    name="password",
                    type="password",
                    autocomplete="current-password",
                    required=True,
                    autofocus=True,
                    error=error,
                ),
                ui.form_actions(ui.button("Sign in", "submit", icon="login")),
                endpoint=routes.sign_in,
            ),
        ),
        css=_SIGN_IN,
    )


# --- conversations ---


def conversation_title(threads: Sequence[ChatThread], /, *, current: UUID) -> str:
    return next(
        (thread.title for thread in threads if thread.identifier == current),
        "New conversation",
    )


def sidebar(threads: Sequence[ChatThread], /, *, current: UUID, protected: bool) -> Node:
    return htmx.div(
        ui.vstack(
            ui.link_button(
                "New conversation", href=routes.new_conversation, variant="primary", icon="plus"
            ),
            thread_list(threads, current=current),
            ui.button("Sign out", Action(endpoint=routes.sign_out), variant="ghost", icon="logout")
            if protected
            else None,
        ),
        css=_SIDEBAR,
    )


@view(name="threads")
def thread_list(threads: Sequence[ChatThread], /, *, current: UUID) -> Node:
    return ui.region(
        ui.list_view(
            *(_thread_row(thread, current=current) for thread in threads),
            label="Conversations",
            divided=False,
        )
        if threads
        else ui.text("No conversations yet.", tone="muted"),
        id=thread_list.target(),
        live="off",
        refresh=Refresh(
            endpoint=Endpoint(routes.threads, query={"current": str(current)}),
            on=THREADS,
        ),
    )


def _thread_row(thread: ChatThread, /, *, current: UUID) -> Node:
    return ui.list_row(
        thread.title,
        description=moment(thread.updated),
        trailing=ui.icon_button(
            "trash",
            f"Delete {thread.title}",
            Action(
                endpoint=Endpoint(
                    routes.remove_thread,
                    thread=str(thread.identifier),
                    query={"current": str(current)},
                ),
                confirm=f"Delete the conversation “{thread.title}”?",
            ),
            size="small",
        ),
        href=Endpoint(routes.conversation_page, thread=str(thread.identifier)),
        current=thread.identifier == current,
    )


# --- a conversation ---


@view(name="heading")
def conversation_heading(title: str, /) -> Node:
    return ui.header_bar(title)


def conversation(
    thread: UUID,
    history: Paginated[ConversationTurn],
    /,
    *,
    title: str,
    models: Sequence[ChatModel],
    selected: str | None,
) -> Node:
    return htmx.div(
        ui.hstack(
            conversation_heading(title),
            _model_picker(models, selected=selected) if models else None,
            justify="between",
            wrap=True,
        ),
        ui.chat_log(
            _welcome(),
            *messages(thread, history),
            label="Conversation",
            id=_LOG,
        ),
        ui.chat_composer(
            endpoint=Endpoint(routes.send_message, thread=str(thread)),
            target=_LOG,
            name=MESSAGE_FIELD,
            id=_COMPOSER,
            placeholder="Message",
            autofocus=True,
            attachments=ChatAttachments(
                name=FILES_FIELD,
                # of all models - the one chosen is known, and its types checked, once it is sent
                accept=sorted(
                    {
                        f"{accepted}*" if accepted.endswith("/") else accepted
                        for model in models
                        for accepted in model.accepts
                    }
                ),
                max_size=MAX_FILE_SIZE,
            ),
        )
        if models
        else ui.chat_closed(
            "No model provider is configured - set OPENAI_API_KEY or GEMINI_API_KEY."
        ),
        css=_SCREEN,
        # the model stands outside of the form of the composer and is sent with it
        hx_include_inherited=f"#{_MODEL.id}",
    )


_PROVIDERS: Final[dict[str, str]] = {"openai": "OpenAI", "gemini": "Google"}


def _model_picker(models: Sequence[ChatModel], /, *, selected: str | None) -> Node:
    return ui.select(
        "Model",
        name=MODEL_FIELD,
        id=_MODEL,
        options=[
            OptionGroup(
                label=label,
                options=[
                    Option(value=model.identifier, label=model.label)
                    for model in models
                    if model.provider == provider
                ],
            )
            for provider, label in _PROVIDERS.items()
            if any(model.provider == provider for model in models)
        ],
        value=selected
        if any(model.identifier == selected for model in models)
        else models[0].identifier,
        required=True,
    )


def _welcome() -> Node:
    return htmx.div(
        ui.empty_state(
            "Ask anything or attach a file. I can also tell the time, do maths and read web pages.",
            title="How can I help?",
            heading_level=2,
            icon="sparkles",
            actions=ui.vstack(
                *(
                    ui.button(text, variant="secondary", data={"suggestion": text})
                    for text in _SUGGESTIONS
                ),
                gap="small",
            ),
        ),
        css=_WELCOME,
    )


# --- messages ---


class StoredTurn(State):
    """Where the files of a turn are read from, once it is stored."""

    thread: UUID
    turn: UUID

    def file(self, index: int, /) -> Endpoint:
        return Endpoint(
            routes.conversation_file,
            thread=str(self.thread),
            turn=str(self.turn),
            index=index,
        )


def messages(thread: UUID, history: Paginated[ConversationTurn], /) -> Iterator[Node]:
    """Items of the log for a page of stored turns, led by the source of the earlier ones."""
    if history.token is not None:
        yield ui.chat_earlier(
            endpoint=Endpoint(
                routes.earlier_messages,
                thread=str(thread),
                query={"before": str(history.token)},
            )
        )

    for turn in history.items:
        stored = StoredTurn(thread=thread, turn=turn.identifier)
        if isinstance(turn, ConversationUserTurn):
            yield user_message(
                MultimodalContent.of(*turn.content),
                id=f"message-{turn.identifier}",
                at=turn.created,
                stored=stored,
            )

        else:
            yield from answer(answer_blocks(turn), key=str(turn.identifier), stored=stored)


def answer_id(key: str, index: int, /) -> str:
    return f"answer-{key}-{index}"


def answer(blocks: Sequence[ChatBlock], /, *, key: str, stored: StoredTurn) -> Iterator[Node]:
    files: Iterator[int] = count()
    for index, block in enumerate(blocks):
        yield answer_item(
            block,
            id=answer_id(key, index),
            source=stored.file(next(files)) if isinstance(block, ChatMedia) else None,
        )

    if silent(blocks):
        yield answer_ending("silent", id=answer_id(key, len(blocks)))


def silent(blocks: Sequence[ChatBlock], /) -> bool:
    """Whether a complete answer has nothing to tell - it only reasoned or used tools, if that."""
    return not blocks or isinstance(blocks[-1], ChatReasoning | ChatTool)


class Growing(State):
    """The text which is being written."""

    block: ChatText | ChatReasoning


class Awaited(State):
    """What the model has not started yet."""


type AnswerItem = ChatBlock | Growing | Awaited


# an answer which ended in another way than with its text
type Ending = Literal["silent", "blocked", "failed"]


def answer_ending(ending: Ending, /, *, id: str) -> Node:  # noqa: A002
    match ending:
        case "silent":
            return ui.chat_notice("The assistant had nothing to add.", id=id)

        case "blocked":
            return ui.chat_notice(
                "Response has been blocked due to safety reasons.", tone="warning", id=id
            )

        case "failed":
            return ui.chat_notice("Responding failed, try again.", tone="error", id=id)


def unfinished(blocks: Sequence[ChatBlock], /) -> Sequence[AnswerItem]:
    """Items of an answer which goes on after the blocks."""
    match blocks:
        case [*done, ChatText() | ChatReasoning() as block]:
            return (*done, Growing(block=block))

        case [*_, ChatMedia()]:
            return blocks  # may be all of it

        case _ if any(isinstance(block, ChatTool) and block.response is None for block in blocks):
            return blocks

        case _:
            return (*blocks, Awaited())


def user_message(
    content: MultimodalContent,
    /,
    *,
    id: str,  # noqa: A002
    at: datetime | None = None,
    stored: StoredTurn | None = None,
) -> Node:
    text: str = "".join(
        part.text
        for part in content.parts
        if isinstance(part, TextContent) and file_name(part) is None
    )
    shown: Sequence[Node] = (ui.markdown(text, breaks=True, copy=True),) if text else ()
    attachments: Sequence[ChatAttachment] = ()
    for index, file in enumerate(content_files(content)):
        source: Endpoint | None = stored.file(index) if stored is not None else None
        if source is not None and (media := _media(file, source)) is not None:
            shown = (*shown, media)

        else:
            attachments = (*attachments, _attachment(file, source))

    return ui.chat_message(
        htmx.fragment(*shown) if shown else None,
        author="You",
        side="outgoing",
        at=at,
        attachments=attachments,
        id=id,
    )


def answer_item(
    item: AnswerItem,
    /,
    *,
    id: str,  # noqa: A002
    source: Endpoint | None = None,
) -> Node:
    match item:
        case Awaited():
            return ui.chat_step("Thinking", status=ChatPending(), id=id)

        case Growing(block=block):
            return _written(block, status=ChatPending(), id=id)

        case ChatText() | ChatReasoning():
            return _written(item, status=None, id=id)

        case ChatTool():
            return _tool(item, id=id)

        case ChatMedia(content=content):
            media: Node | None = _media(content, source) if source is not None else None
            return ui.chat_message(
                media,
                author="Assistant",
                attachments=() if media is not None else (_attachment(content, source),),
                id=id,
            )


def _written(
    block: ChatText | ChatReasoning,
    /,
    *,
    status: ChatPending | None,
    id: str,  # noqa: A002
) -> Node:
    content: Node = ui.markdown(block.text, breaks=True, copy=True)
    match block:
        case ChatText():
            return ui.chat_message(content, author="Assistant", status=status, id=id)

        case ChatReasoning():
            return ui.chat_step("Reasoning", content, status=status, id=id)


def _tool(tool: ChatTool, /, *, id: str) -> Node:  # noqa: A002
    # sorted, the database does not keep the order they were given in
    named: dict[str, BasicValue] = dict(sorted(tool.request.arguments.items()))
    arguments: Node = ui.json_block(named, label="Arguments")
    summary: str = ", ".join(
        f"{name}: {value}" if len(named) > 1 else str(value) for name, value in named.items()
    ).strip()
    if tool.response is None:
        return ui.chat_step(
            tool.request.tool,
            arguments,
            description=summary or None,
            status=ChatPending(),
            id=id,
        )

    return ui.chat_step(
        tool.request.tool,
        arguments,
        ui.code_block(tool.response.content.to_str()[:_MAX_TOOL_RESULT], label="Result"),
        description=summary or None,
        status=ChatStatus(text="Done", tone="success")
        if tool.response.status == "success"
        else ChatStatus(text="Failed", tone="error"),
        id=id,
    )


def _media(file: ChatFile, source: Endpoint, /) -> Node | None:
    if not isinstance(file, ResourceContent):
        return None

    name: str = file_name(file) or file.mime_type
    match file.mime_type.partition("/")[0]:
        case "image":  # opens in full size
            return htmx.a(
                htmx.img(src=address(source), alt=name, css=_MEDIA),
                href=address(source),
                target="_blank",
                rel="noopener",
            )

        case "audio":
            return htmx.audio(src=address(source), controls=True, aria_label=name, css=_MEDIA)

        case "video":
            return htmx.video(src=address(source), controls=True, aria_label=name, css=_MEDIA)

        case _:
            return None


def _attachment(file: ChatFile, source: Endpoint | None, /) -> ChatAttachment:
    return ChatAttachment(
        name=file_name(file) or "file",
        size=len(file.to_bytes()) if isinstance(file, ResourceContent) else len(file.text.encode()),
        endpoint=source,
    )
