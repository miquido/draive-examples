from collections.abc import Iterator, Sequence
from functools import reduce

from draive import (
    ConversationAssistantTurn,
    ConversationEvent,
    ConversationOutputChunk,
    ModelReasoning,
    ModelReasoningChunk,
    ModelToolRequest,
    ModelToolResponse,
    MultimodalContent,
    MultimodalContentPart,
    ResourceContent,
    State,
    TextContent,
)

__all__ = (
    "ChatBlock",
    "ChatFile",
    "ChatMedia",
    "ChatReasoning",
    "ChatText",
    "ChatTool",
    "answer_blocks",
    "content_files",
    "extended",
    "file_name",
    "text_file",
)


# a file of a message - models read text files as text, the name tells them from what was typed
type ChatFile = ResourceContent | TextContent


def file_name(part: MultimodalContentPart, /) -> str | None:
    """Name of the file which the part holds, None when it is not a file."""
    match part:
        case ResourceContent():
            return part.meta.get_str("name", default="file")

        case TextContent():
            return part.meta.get_str("name")

        case _:
            return None


def text_file(text: str, /, *, name: str, position: int) -> ChatFile:
    # texts next to each other are joined when their meta is equal - the position keeps files of
    # the same name apart
    return TextContent.of(text, meta={"name": name, "position": position})


def content_files(content: MultimodalContent, /) -> Sequence[ChatFile]:
    """Files of the content, in the order they appear in it."""
    return tuple(
        part
        for part in content.parts
        if isinstance(part, ResourceContent | TextContent) and file_name(part) is not None
    )


class ChatText(State):
    text: str


class ChatReasoning(State):
    text: str


class ChatTool(State):
    request: ModelToolRequest
    response: ModelToolResponse | None = None  # None while the tool is running


class ChatMedia(State):
    content: ResourceContent


# what an answer is made of, in the order it was produced
type ChatBlock = ChatText | ChatReasoning | ChatTool | ChatMedia


def extended(  # noqa: PLR0911 - one for each kind of a chunk
    blocks: Sequence[ChatBlock],
    chunk: ConversationOutputChunk,
    /,
) -> Sequence[ChatBlock]:
    """Blocks of an answer with its next chunk - the same for a streamed and a stored answer."""
    match chunk:
        case TextContent(text=text) if text:
            if blocks and isinstance(last := blocks[-1], ChatText):
                return (*blocks[:-1], ChatText(text=last.text + text))

            return (*blocks, ChatText(text=text))

        case ModelReasoningChunk() if text := chunk.reasoning_chunk.to_str():
            if blocks and isinstance(last := blocks[-1], ChatReasoning):
                return (*blocks[:-1], ChatReasoning(text=last.text + text))

            return (*blocks, ChatReasoning(text=text))

        case ResourceContent():
            return (*blocks, ChatMedia(content=chunk))

        case ConversationEvent(event="tool_request", content=content) if content is not None:
            return (*blocks, ChatTool(request=content.to_state(ModelToolRequest)))

        case ConversationEvent(event="tool_response", content=content) if content is not None:
            response: ModelToolResponse = content.to_state(ModelToolResponse)
            return tuple(_responded(block, response) for block in blocks)

        case _:
            return blocks  # other parts are not displayed


def _responded(block: ChatBlock, response: ModelToolResponse, /) -> ChatBlock:
    match block:
        case ChatTool(request=request, response=None) if request.identifier == response.identifier:
            return ChatTool(request=request, response=response)

        case _:
            return block


def answer_blocks(turn: ConversationAssistantTurn, /) -> Sequence[ChatBlock]:
    initial: Sequence[ChatBlock] = ()
    return reduce(extended, _chunks(turn), initial)


def _chunks(turn: ConversationAssistantTurn, /) -> Iterator[ConversationOutputChunk]:
    for element in turn.content:
        match element:
            case ModelReasoning():
                yield ModelReasoningChunk.of(TextContent.of(element.reasoning.to_str()))

            case ConversationEvent():
                yield element

            case _:
                yield from element.parts
