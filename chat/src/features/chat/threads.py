from collections.abc import Sequence
from datetime import datetime
from typing import cast
from uuid import UUID

from draive import ConversationUserTurn, State, TextContent
from draive.postgres import Postgres, PostgresRow

from features.chat.content import file_name

__all__ = (
    "ChatThread",
    "delete_thread",
    "list_threads",
)


TITLE_LENGTH: int = 60


class ChatThread(State):
    identifier: UUID
    title: str
    updated: datetime


async def list_threads(limit: int = 50) -> Sequence[ChatThread]:
    # the memory stores the turns of all threads within a single table - the threads are
    # listed from it by the latest activity, each titled with the beginning of its first message
    rows: Sequence[PostgresRow] = await Postgres.fetch(
        """
        SELECT
            threads.thread_id,
            threads.updated,
            (
                SELECT
                    payload::TEXT

                FROM
                    conversation_memory AS memory

                WHERE
                    memory.thread_id = threads.thread_id
                AND
                    memory.turn = 'user'

                ORDER BY
                    memory.created ASC

                LIMIT 1
            ) AS first_message

        FROM (
            SELECT
                thread_id,
                MAX(created) AS updated

            FROM
                conversation_memory

            GROUP BY
                thread_id

            ORDER BY
                updated DESC

            LIMIT $1::BIGINT
        ) AS threads

        ORDER BY
            threads.updated DESC;
        """,  # nosec: B608
        limit,
    )

    return tuple(
        ChatThread(
            identifier=UUID(cast(str, row["thread_id"])),
            title=_title(cast(str | None, row["first_message"])),
            updated=cast(datetime, row["updated"]),
        )
        for row in rows
    )


async def delete_thread(thread: UUID) -> None:
    await Postgres.execute(
        """
        DELETE FROM
            conversation_memory

        WHERE
            thread_id = $1::TEXT;
        """,
        str(thread),
    )


def _title(payload: str | None) -> str:
    if payload is None:
        return "New chat"

    turn: ConversationUserTurn = ConversationUserTurn.from_json(payload)
    for content in turn.content:
        for part in content.parts:
            if not isinstance(part, TextContent) or file_name(part) is not None:
                continue  # the title is what was typed

            if text := part.text.strip():
                return text[:TITLE_LENGTH] + ("…" if len(text) > TITLE_LENGTH else "")

    return "Attachment"  # a message without any text
