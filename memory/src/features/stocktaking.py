from asyncio import sleep
from collections.abc import AsyncGenerator, Mapping
from typing import Annotated, Final, Literal

from draive import (
    Agent,
    AgentMemory,
    Description,
    ProcessingEvent,
    TextContent,
    ToolOutputChunk,
    retry,
    tool,
)

__all__ = (
    "PROGRESS",
    "stocktaking_agent",
)

PROGRESS: Final[str] = "progress"

_WORK_SECONDS: float = 4  # long enough to interrupt it

_SHELVES: Final[Mapping[str, str]] = {
    "A": "coffee: 42, tea: 7",
    "B": "sugar: 15, salt: 3",
    "C": "rice: 28, pasta: 31",
    "D": "honey: 9, jam: 12",
}


def stocktaking_agent(memory: AgentMemory, /) -> Agent:
    """Agent counting products, its memory stores each step of the work once it is done."""
    return Agent.generative(
        "stocktaker",  # the memory keeps threads of an agent under its name
        instructions=INSTRUCTION,
        tools=(count_shelf, order_product),
        memory=memory,
    )


# Counting changes nothing, so it can be repeated. That is what `retry` says about a tool -
# a call which was interrupted runs again when the agent resumes.
@tool(description="Count products on a shelf")
@retry
async def count_shelf(
    shelf: Annotated[Literal["A", "B", "C", "D"], Description("Shelf to be counted")],
) -> AsyncGenerator[ToolOutputChunk]:
    yield ProcessingEvent.of(PROGRESS, f"Counting shelf {shelf}...")
    await sleep(_WORK_SECONDS)
    yield TextContent.of(_SHELVES[shelf])


# Ordering twice would be a mistake. Without `retry` the agent is told that the call was
# interrupted and nobody knows if it was done, what to do about it is up to the instructions.
@tool(description="Order more of a product from the supplier")
async def order_product(
    product: Annotated[str, Description("Name of the product")],
    quantity: Annotated[int, Description("Number of pieces")],
) -> AsyncGenerator[ToolOutputChunk]:
    yield ProcessingEvent.of(PROGRESS, f"Ordering {quantity} x {product}...")
    await sleep(_WORK_SECONDS)
    yield TextContent.of(f"Ordered {quantity} x {product}")


INSTRUCTION: Final[str] = """\
You are taking care of a warehouse with shelves A, B, C and D.

When asked for stocktaking:
- count each of the shelves, always one at a time,
- then order 20 pieces of each product with less than 5 left,
- then list all products with their quantities and what was ordered.

When an order was interrupted do not repeat it, ask to verify it with the supplier instead.

Each message starts with its date. Answer questions about the past from this conversation,\
 do not count again unless asked for it.
"""
