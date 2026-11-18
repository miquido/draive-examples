from collections.abc import Sequence
from datetime import datetime
from typing import Any, cast
from uuid import UUID

from draive import ConversationUserTurn, TextContent
from draive.postgres import Postgres, PostgresRow

__all__ = (
    "delete_thread",
    "list_threads",
)


TITLE_LENGTH: int = 60


async def list_threads(limit: int = 50) -> Sequence[dict[str, Any]]:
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
        {
            "id": cast(str, row["thread_id"]),
            "title": _title(cast(str | None, row["first_message"])),
            "updated": cast(datetime, row["updated"]).isoformat(),
        }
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
            if isinstance(part, TextContent) and (text := part.text.strip()):
                return text[:TITLE_LENGTH] + ("…" if len(text) > TITLE_LENGTH else "")

    return "Attachment"  # a message without any text
