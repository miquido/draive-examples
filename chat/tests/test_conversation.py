from collections.abc import AsyncGenerator, Iterable, MutableSequence
from typing import Any
from uuid import UUID, uuid4

import pytest
from draive import (
    ConversationMemory,
    ConversationTurn,
    GenerativeModel,
    MultimodalContent,
    Paginated,
    Pagination,
    TextContent,
    ctx,
)

from features.chat import chat_stream, conversation

THREAD: UUID = uuid4()


@pytest.fixture
def stored(monkeypatch: pytest.MonkeyPatch) -> MutableSequence[ConversationTurn]:
    """Turns of the thread, kept here instead of the database."""
    remembered: list[ConversationTurn] = []

    async def fetch(pagination: Pagination, **_: Any) -> Paginated[ConversationTurn]:
        return Paginated(remembered[-pagination.limit :], pagination=pagination.with_token(None))

    async def recall(pagination: Pagination | None = None, **_: Any) -> Any:
        return tuple(element for turn in remembered for element in turn.to_model_context())

    async def remember(turns: Iterable[ConversationTurn], **_: Any) -> None:
        remembered.extend(turns)

    memory = ConversationMemory(fetching=fetch, recalling=recall, remembering=remember)
    monkeypatch.setattr(
        conversation.PostgresConversationMemory,
        "prepare",
        lambda thread: memory,
    )
    return remembered


async def _generating(**_: Any) -> AsyncGenerator[Any]:
    yield TextContent.of("Hello ")
    yield TextContent.of("there")


async def _failing(**_: Any) -> AsyncGenerator[Any]:
    yield TextContent.of("Hello ")
    raise RuntimeError("Model failure")


def _answer() -> AsyncGenerator[Any]:
    return chat_stream(THREAD, MultimodalContent.of("Hi"), "test-model")


@pytest.mark.asyncio
async def test_complete_answer_is_stored_with_its_message(
    stored: MutableSequence[ConversationTurn],
) -> None:
    async with ctx.scope("test", GenerativeModel(generating=_generating)):
        assert [chunk.to_str() async for chunk in _answer()] == ["Hello ", "there"]

    assert [turn.turn for turn in stored] == ["user", "assistant"]


@pytest.mark.asyncio
async def test_stopped_answer_is_not_stored(
    stored: MutableSequence[ConversationTurn],
) -> None:
    async with ctx.scope("test", GenerativeModel(generating=_generating)):
        async with ctx.closing(_answer()) as stream:
            await anext(stream)

    assert not stored


@pytest.mark.asyncio
async def test_failed_answer_is_not_stored(
    stored: MutableSequence[ConversationTurn],
) -> None:
    async with ctx.scope("test", GenerativeModel(generating=_failing)):
        with pytest.raises(RuntimeError, match="Model failure"):
            async for _ in _answer():
                pass

    assert not stored


@pytest.mark.asyncio
async def test_thread_deleted_while_answering_stays_deleted(
    stored: MutableSequence[ConversationTurn],
) -> None:
    async with ctx.scope("test", GenerativeModel(generating=_generating)):
        async for _ in _answer():
            pass

        async for _ in _answer():
            stored.clear()

    assert not stored
