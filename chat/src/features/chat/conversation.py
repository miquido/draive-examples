from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Any, cast
from uuid import UUID

from draive import (
    Conversation,
    ConversationAssistantTurn,
    ConversationMemory,
    ConversationOutputStream,
    ConversationTurn,
    ConversationUserTurn,
    MultimodalContent,
    Paginated,
    Pagination,
    ctx,
)
from draive.postgres import Postgres, PostgresConversationMemory, PostgresRow

from features.chat.tools import available_tools

__all__ = (
    "chat_history",
    "chat_media_types",
    "chat_stream",
    "chat_turn",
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
        async with ctx.closing(
            Conversation.completion(
                instructions=INSTRUCTION.format(time=datetime.now().isoformat()),
                message=message,
                tools=await available_tools(),
                # recalls the previous turns and remembers the new ones - only once the answer is
                # complete, a stopped or failed one leaves the thread as it was
                memory=await _thread_memory(thread),
            )
        ) as stream:
            async for chunk in stream:
                yield chunk


async def _thread_memory(thread: UUID, /) -> ConversationMemory:
    memory: ConversationMemory = PostgresConversationMemory.prepare(thread=thread)
    continued: bool = bool((await chat_history(thread, limit=1)).items)

    async def remember(turns: Iterable[ConversationTurn], **extra: Any) -> None:
        # deleted while it was answered - storing the answer would bring the thread back. Only
        # deleting it in the very moment between this check and storing still does
        if continued and not (await chat_history(thread, limit=1)).items:
            ctx.log_info(f"Thread {thread} was deleted, its last answer is not stored")
            return

        await memory.remember(*turns, **extra)

    return ConversationMemory(
        fetching=memory.fetch,
        recalling=memory.recall,
        remembering=remember,
    )


async def chat_history(
    thread: UUID,
    *,
    limit: int,
    before: str | None = None,
) -> Paginated[ConversationTurn]:
    """The latest turns of the thread, or those preceding the page which gave the token."""
    return await PostgresConversationMemory.prepare(thread=thread).fetch(
        pagination=Pagination.of(limit=limit, token=before),
    )


async def chat_media_types(thread: UUID) -> Sequence[str]:
    """Types of the files stored in the thread - a model gets all of them with each message."""
    rows: Sequence[PostgresRow] = await Postgres.fetch(
        """
        SELECT DISTINCT
            jsonb_path_query(payload, 'strict $.content.**.mime_type') #>> '{}' AS mime_type

        FROM
            conversation_memory

        WHERE
            thread_id = $1::TEXT;
        """,
        str(thread),
    )
    return tuple(cast(str, row["mime_type"]) for row in rows if row["mime_type"] is not None)


async def chat_turn(thread: UUID, identifier: UUID) -> ConversationTurn | None:
    # the memory gives turns by pages only - a single one is read from its table
    row: PostgresRow | None = await Postgres.fetch_one(
        """
        SELECT
            turn,
            payload::TEXT

        FROM
            conversation_memory

        WHERE
            thread_id = $1::TEXT
        AND
            identifier = $2::UUID;
        """,
        str(thread),
        identifier,
    )
    if row is None:
        return None

    payload: str = cast(str, row["payload"])
    if row["turn"] == "user":
        return ConversationUserTurn.from_json(payload)

    return ConversationAssistantTurn.from_json(payload)
