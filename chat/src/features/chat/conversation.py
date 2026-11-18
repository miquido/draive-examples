from collections.abc import Iterable
from datetime import datetime
from typing import Any
from uuid import UUID

from draive import (
    Conversation,
    ConversationAssistantTurn,
    ConversationEvent,
    ConversationOutputStream,
    ConversationTurn,
    ConversationUserTurn,
    ModelToolRequest,
    ModelToolResponse,
    MultimodalContent,
    Pagination,
    ResourceContent,
    TextContent,
    ctx,
)
from draive.postgres import PostgresConversationMemory

from features.chat.tools import TOOLS

__all__ = (
    "chat_history",
    "chat_stream",
)

INSTRUCTION: str = """\
You are helpful assistant.

Current time is {time}.
"""


async def chat_stream(
    thread: UUID,
    message: MultimodalContent,
    model: str,
) -> ConversationOutputStream:
    # the scope named after a model enters the context preset selecting it
    async with ctx.scope(model):
        # the memory recalls the previous turns of the thread and remembers the new ones
        async for chunk in Conversation.completion(
            instructions=INSTRUCTION.format(time=datetime.now().isoformat()),
            message=message,
            tools=TOOLS,
            memory=PostgresConversationMemory.prepare(thread=thread),
        ):
            yield chunk


async def chat_history(thread: UUID) -> Iterable[dict[str, Any]]:
    page = await PostgresConversationMemory.prepare(thread=thread).fetch(
        pagination=Pagination.of(limit=200),
    )
    return tuple(_turn_view(turn) for turn in page.items)


def _turn_view(turn: ConversationTurn) -> dict[str, Any]:
    parts: list[dict[str, str]] = []
    match turn:
        case ConversationUserTurn() as user:
            contents: Iterable[Any] = user.content

        case ConversationAssistantTurn() as assistant:
            contents = (
                item
                for item in assistant.content
                if isinstance(item, MultimodalContent | ConversationEvent)
            )

    for content in contents:
        if isinstance(content, ConversationEvent):
            _tool_view(content, parts)
            continue

        for part in content.parts:
            match part:
                case TextContent() as text:
                    parts.append({"type": "text", "text": text.text})

                case ResourceContent() as resource:
                    parts.append(
                        {
                            "type": "media",
                            "mime": resource.mime_type,
                            "uri": resource.to_data_uri(),
                        }
                    )

                case _:
                    pass  # other parts are not displayed

    return {"role": turn.turn, "parts": parts}


def _tool_view(event: ConversationEvent, parts: list[dict[str, Any]]) -> None:
    if event.content is None:
        return

    match event.event:
        case "tool_request":
            request = event.content.to_state(ModelToolRequest)
            parts.append(
                {
                    "type": "tool",
                    "id": request.identifier,
                    "tool": request.tool,
                    "arguments": dict(request.arguments),
                }
            )

        case "tool_response":
            response = event.content.to_state(ModelToolResponse)
            for part in parts:
                if part["type"] == "tool" and part["id"] == response.identifier:
                    part["status"] = response.status
                    part["result"] = response.content.to_str()

        case _:
            pass
