"""The agent runs here for real - only the model is replaced and the memory is not in Postgres."""

from collections.abc import AsyncGenerator, MutableSequence
from typing import Any
from uuid import UUID, uuid4

import pytest
from draive import AgentMemory, GenerativeModel, ModelToolRequest, TextContent, ctx

from features import stocktaking
from features.stocktaking import stocktaking_agent

THREAD: UUID = uuid4()


@pytest.fixture(autouse=True)
def _instant(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(stocktaking, "_WORK_SECONDS", 0)


def _model(*requests: ModelToolRequest, contexts: MutableSequence[str]) -> GenerativeModel:
    """Model requesting tools one after another, then answering."""
    remaining = iter(requests)

    async def generating(*, context: Any, **_: Any) -> AsyncGenerator[Any]:
        contexts.append(str(context))
        yield next(remaining, TextContent.of(f"Answer {len(contexts)}"))

    return GenerativeModel(generating=generating)


def _count(shelf: str) -> ModelToolRequest:
    return ModelToolRequest.of(shelf, tool="count_shelf", arguments={"shelf": shelf})


async def _outputs(stream: AsyncGenerator[Any], *, until: str | None = None) -> list[str]:
    """What the agent has passed on, interrupted once it does `until`."""
    outputs: list[str] = []
    async with ctx.closing(stream):
        async for chunk in stream:
            outputs.append(getattr(chunk, "content", chunk).to_str())
            if outputs[-1] == until:
                break

    return outputs


@pytest.mark.asyncio
async def test_interrupted_work_is_resumed_without_repeating_finished_steps() -> None:
    contexts: list[str] = []
    memory: AgentMemory = AgentMemory.volatile()
    async with ctx.scope("test", _model(_count("A"), _count("B"), contexts=contexts)):
        await _outputs(
            stocktaking_agent(memory).call(thread=THREAD, input="Count"),
            until="Counting shelf B...",
        )
        resumed = await _outputs(stocktaking_agent(memory).resume(thread=THREAD))
        repeated = await _outputs(stocktaking_agent(memory).resume(thread=THREAD))

    assert resumed == ["Counting shelf B...", "Answer 3"]
    assert "coffee: 42" in contexts[-1]
    assert "sugar: 15" in contexts[-1]
    assert not repeated  # nothing is left


@pytest.mark.asyncio
async def test_interrupted_order_is_reported_instead_of_repeating() -> None:
    contexts: list[str] = []
    memory: AgentMemory = AgentMemory.volatile()
    order = ModelToolRequest.of(
        "order", tool="order_product", arguments={"product": "salt", "quantity": 20}
    )
    async with ctx.scope("test", _model(order, contexts=contexts)):
        await _outputs(
            stocktaking_agent(memory).call(thread=THREAD, input="Order"),
            until="Ordering 20 x salt...",
        )
        resumed = await _outputs(stocktaking_agent(memory).resume(thread=THREAD))

    assert resumed == ["Answer 2"]
    assert "Tool execution was interrupted" in contexts[-1]


@pytest.mark.asyncio
async def test_later_session_knows_the_earlier_one() -> None:
    contexts: list[str] = []
    memory: AgentMemory = AgentMemory.volatile()
    async with ctx.scope("test", _model(_count("A"), contexts=contexts)):
        await _outputs(stocktaking_agent(memory).call(thread=THREAD, input="Count"))
        await _outputs(stocktaking_agent(memory).call(thread=THREAD, input="What was there?"))

    assert "coffee: 42" in contexts[-1]
    assert "Answer 2" in contexts[-1]
