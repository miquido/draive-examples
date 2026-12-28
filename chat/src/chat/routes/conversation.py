import re
from collections.abc import AsyncGenerator, Iterator, Mapping, Sequence
from contextlib import aclosing
from time import monotonic
from typing import Final
from uuid import UUID, uuid4

from draive import (
    ConversationAssistantTurn,
    ConversationOutputChunk,
    ConversationTurn,
    ConversationUserTurn,
    GuardrailsModerationException,
    ModelReasoningChunk,
    MultimodalContent,
    ResourceContent,
    TextContent,
    ctx,
)
from paive import (
    Endpoint,
    MultipartForm,
    Node,
    PageSide,
    ServerEvent,
    UploadedFile,
    address,
    changed,
    download_response,
    event_stream_response,
    fragment_response,
    page,
    read_multipart,
    ui,
)
from paive.markup import htmx
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import RedirectResponse, Response

from chat import routes, views
from chat.access import Access
from chat.config import (
    MAX_FILE_SIZE,
    MAX_MESSAGE_LENGTH,
    MAX_REQUEST_SIZE,
    ChatModel,
    available_models,
    model_for,
)
from features.chat import (
    ChatBlock,
    ChatFile,
    ChatMedia,
    chat_history,
    chat_media_types,
    chat_stream,
    chat_turn,
    content_files,
    extended,
    file_name,
    list_threads,
    text_file,
)

__all__ = (
    "conversation_file",
    "conversation_page",
    "earlier_messages",
    "new_conversation",
    "send_message",
)

_PAGE_TURNS: Final[int] = 40
_MODEL_COOKIE: Final[str] = "chat-model"
# each change of a growing answer sends the whole changed block again - a few a second read well
_STREAM_PACE: Final[float] = 0.2
# a long block takes long to render, which holds everyone else served - it is sent less often then
_STREAM_IDLE: Final[int] = 4  # times longer than the rendering took


async def new_conversation(request: Request) -> Response:
    # a conversation is stored with its first answer, until then it is only an address
    return RedirectResponse(
        address(Endpoint(routes.conversation_page, thread=str(uuid4()))),
        status_code=303,
    )


async def conversation_page(request: Request) -> Response:
    thread: UUID = request.path_params["thread"]
    history = await chat_history(thread, limit=_PAGE_TURNS)
    threads = await list_threads()
    title: str = views.conversation_title(threads, current=thread)
    return page(
        title,
        views.conversation(
            thread,
            history,
            title=title,
            models=available_models(),
            selected=request.cookies.get(_MODEL_COOKIE),
        ),
        side=PageSide(
            content=views.sidebar(
                threads,
                current=thread,
                protected=ctx.state(Access).protected,
            ),
            menu_label="Conversations",
        ),
        width="full",
        script=views.SUGGESTIONS_SCRIPT,
    )


async def earlier_messages(request: Request) -> Response:
    thread: UUID = request.path_params["thread"]
    try:
        history = await chat_history(
            thread,
            limit=_PAGE_TURNS,
            before=request.query_params["before"],
        )

    except (KeyError, ValueError) as exc:
        raise HTTPException(404) from exc

    return fragment_response(htmx.fragment(*views.messages(thread, history)))


async def send_message(request: Request) -> Response:
    thread: UUID = request.path_params["thread"]
    form: MultipartForm | None = await read_multipart(request, limit=MAX_REQUEST_SIZE)
    if form is None:
        return _refused("The message and its files are too large.", status_code=413)

    text: str = form.fields.get(views.MESSAGE_FIELD, ("",))[0].strip()
    files: Sequence[UploadedFile] = form.files.get(views.FILES_FIELD, ())
    if not text and not files:
        return _refused("Write a message first.")

    if len(text) > MAX_MESSAGE_LENGTH:
        return _refused("The message is too long.", status_code=413)

    try:
        model: ChatModel = model_for(form.fields.get(views.MODEL_FIELD, (None,))[0])
        message: MultimodalContent = MultimodalContent.of(
            text,
            *(_attached(file, model, position=index) for index, file in enumerate(files)),
        )

    except ValueError as exc:
        return _refused(str(exc))

    # the whole conversation goes to the model, not only the message
    for mime_type in await chat_media_types(thread):
        if not model.supports(mime_type):
            return _refused(
                f"{model.label} does not accept files sent earlier in this conversation "
                f"({mime_type}) - choose another model or start a new conversation."
            )

    response: Response = event_stream_response(_events(_answer(thread, message, model)))
    # the next conversation starts with the model used last
    response.set_cookie(_MODEL_COOKIE, model.identifier, httponly=True, samesite="lax")
    return response


def _refused(text: str, /, *, status_code: int = 422) -> Response:
    # shown under the message, which stays in the composer with its files
    return fragment_response(htmx.fragment(text), status_code=status_code)


def _attached(file: UploadedFile, model: ChatModel, /, *, position: int) -> ChatFile:
    # the name and the type are what the browser sent - the name is only shown, never a path
    name: str = "".join(
        character if character.isprintable() and character not in "/\\" else "_"
        for character in file.filename
    ).strip(" .")
    if not name:
        raise ValueError("An attached file has no name.")

    mime_type: str = file.content_type.partition(";")[0].strip().lower()
    if not model.supports(mime_type):
        raise ValueError(
            f"{model.label} does not accept {name} ({mime_type or 'unknown type'}) - "
            "remove it or choose another model."
        )

    if len(file.data) > MAX_FILE_SIZE:
        raise ValueError(f"{name} is too large, {MAX_FILE_SIZE // 1024**2} MB at most.")

    if not mime_type.startswith("text/"):
        return ResourceContent.of(file.data, mime_type=mime_type, meta={"name": name})

    if b"\0" in file.data:  # the database does not store it as a text
        raise ValueError(f"{name} is not a text.")

    try:
        return text_file(file.data.decode(), name=name, position=position)

    except UnicodeDecodeError as exc:
        raise ValueError(f"{name} is not a UTF-8 text.") from exc


async def _events(answer: AsyncGenerator[Node], /) -> AsyncGenerator[Node | ServerEvent]:
    async with aclosing(ui.chat_stream(answer)) as items:
        async for item in items:
            yield item

    # a new conversation shows up in the list with its first answer, others move to its top
    yield ServerEvent(name=changed(views.THREADS))


async def _answer(
    thread: UUID,
    message: MultimodalContent,
    model: ChatModel,
    /,
) -> AsyncGenerator[Node]:
    """Items of the conversation, each one again whenever it changes.

    All of it runs within the request which sent the message: stopping the answer or leaving the
    page closes the connection, which cancels the model and its tools as well.
    """
    key: str = uuid4().hex  # the ids of the items, apart from those of other answers
    message_id: str = f"message-{key}"
    yield views.user_message(message, id=message_id)

    blocks: Sequence[ChatBlock] = ()
    shown: Sequence[views.AnswerItem] = (views.Awaited(),)
    yield views.answer_item(shown[0], id=views.answer_id(key, 0))
    ending: views.Ending | None = None
    try:
        async with aclosing(_blocks(chat_stream(thread, message, model.identifier))) as stream:
            async for blocks in stream:
                items: Sequence[views.AnswerItem] = views.unfinished(blocks)
                for index, item in _changes(shown, items):
                    yield views.answer_item(item, id=views.answer_id(key, index))

                shown = items

        if views.silent(blocks):
            ending = "silent"

    except GuardrailsModerationException as exc:
        ctx.log_error("Guardrails exception", exception=exc)
        ending = "blocked"

    except Exception as exc:
        ctx.log_error("Responding failed", exception=exc)
        ending = "failed"

    for index, item in _changes(shown, blocks):
        yield views.answer_item(item, id=views.answer_id(key, index))

    if ending is not None:  # in the place of what was awaited, if anything was
        yield views.answer_ending(ending, id=views.answer_id(key, len(blocks)))

    if ending in ("blocked", "failed"):
        return  # nothing was stored

    for node in await _stored(thread, message, blocks, key=key, message_id=message_id):
        yield node


async def _blocks(
    stream: AsyncGenerator[ConversationOutputChunk],
    /,
) -> AsyncGenerator[Sequence[ChatBlock]]:
    """The answer so far, a few times a second - all of it at last, also when it fails."""
    blocks: Sequence[ChatBlock] = ()
    resumed: float = 0  # when the next text is due, the first one at once
    try:
        async with aclosing(stream):
            async for chunk in stream:
                blocks = extended(blocks, chunk)
                if isinstance(chunk, TextContent | ModelReasoningChunk) and monotonic() < resumed:
                    continue  # sent with a later chunk

                started: float = monotonic()
                yield blocks  # taken again once it is rendered
                rendered: float = monotonic()
                resumed = rendered + max(_STREAM_PACE, (rendered - started) * _STREAM_IDLE)

    except Exception:
        yield blocks
        raise

    yield blocks


async def _stored(
    thread: UUID,
    message: MultimodalContent,
    blocks: Sequence[ChatBlock],
    /,
    *,
    key: str,
    message_id: str,
) -> Sequence[Node]:
    """Items with files once more - the turns are stored now, so media can be read from them."""
    if not content_files(message) and not any(isinstance(block, ChatMedia) for block in blocks):
        return ()

    match (await chat_history(thread, limit=2)).items:
        case [ConversationUserTurn() as user, ConversationAssistantTurn() as answer] if (
            MultimodalContent.of(*user.content) == message
        ):
            return (
                views.user_message(
                    message,
                    id=message_id,
                    stored=views.StoredTurn(thread=thread, turn=user.identifier),
                ),
                *views.answer(
                    blocks,
                    key=key,
                    stored=views.StoredTurn(thread=thread, turn=answer.identifier),
                ),
            )

        case _:
            return ()  # another message of this conversation was answered at the same time


def _changes(
    before: Sequence[views.AnswerItem],
    after: Sequence[views.AnswerItem],
    /,
) -> Iterator[tuple[int, views.AnswerItem]]:
    return (
        (index, item)
        for index, item in enumerate(after)
        if index >= len(before) or before[index] != item
    )


_RANGE: Final[re.Pattern[str]] = re.compile(r"bytes=(\d{1,18})-(\d{0,18})")


async def conversation_file(request: Request) -> Response:
    """A file of a stored turn - media to show in the page, anything else to save."""
    turn: ConversationTurn | None = await chat_turn(
        request.path_params["thread"],
        request.path_params["turn"],
    )
    if turn is None:
        raise HTTPException(404)

    files: Sequence[ChatFile] = content_files(
        MultimodalContent.of(
            *(content for content in turn.content if isinstance(content, MultimodalContent))
        )
    )
    index: int = request.path_params["index"]
    if index >= len(files):
        raise HTTPException(404)

    file: ChatFile = files[index]
    if isinstance(file, TextContent):
        return download_response(file.text, filename=file_name(file) or "file.txt")

    content: bytes = file.to_bytes()
    if not file.mime_type.startswith(("image/", "audio/", "video/")):
        return download_response(content, filename=file_name(file) or "file")

    headers: Mapping[str, str] = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, no-store",
        # the type is the one the browser sent with the file: nothing of it may run, an svg included
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
        "X-Content-Type-Options": "nosniff",
    }
    # Safari plays only media which it can ask for in parts
    requested: re.Match[str] | None = _RANGE.fullmatch(request.headers.get("range", ""))
    if requested is None or (requested[2] and int(requested[2]) < int(requested[1])):
        return Response(content, media_type=file.mime_type, headers=headers)

    start: int = int(requested[1])
    if start >= len(content):
        return Response(status_code=416, headers={"Content-Range": f"bytes */{len(content)}"})

    end: int = min(int(requested[2] or len(content)), len(content) - 1)
    return Response(
        content[start : end + 1],
        status_code=206,
        media_type=file.mime_type,
        headers={**headers, "Content-Range": f"bytes {start}-{end}/{len(content)}"},
    )
