import argparse
from asyncio import run
from collections.abc import AsyncGenerator
from datetime import date
from typing import Final
from uuid import UUID

from draive import (
    Agent,
    MultimodalContentPart,
    ProcessingEvent,
    ctx,
    getenv_bool,
    setup_logging,
)
from draive.openai import OpenAI, OpenAIResponsesConfig
from draive.postgres import PostgresAgentMemory, PostgresConnectionPool

from features.stocktaking import PROGRESS, stocktaking_agent

# all runs continue a single conversation, use a thread for each user or subject to separate them
THREAD: Final[UUID] = UUID("5f0c7c1e-6d0b-4b57-9a53-0d2f3a1c8e44")


async def work(message: str | None) -> None:
    async with ctx.scope(
        "memory",
        OpenAIResponsesConfig(model="gpt-6.1-terra"),
        disposables=(OpenAI(), PostgresConnectionPool()),
    ):
        agent: Agent = stocktaking_agent(PostgresAgentMemory.instance())
        # finish what the previous run has left - a new message would close that work instead
        resumed: bool = await _present(agent.resume(thread=THREAD))
        if message is not None or not resumed:
            await _present(
                agent.call(
                    thread=THREAD,
                    input=f"[{date.today()}] {message or 'Do the stocktaking'}",
                )
            )


async def _present(stream: AsyncGenerator[MultimodalContentPart | ProcessingEvent], /) -> bool:
    """Print the stream as it comes, tells if there was anything in it."""
    presented: bool = False
    async with ctx.closing(stream):
        async for chunk in stream:
            presented = True
            if not isinstance(chunk, ProcessingEvent):
                print(chunk.to_str(), end="", flush=True)

            elif chunk.event == PROGRESS:
                print(f"\n{chunk.content.to_str()}", flush=True)

    if presented:
        print()

    return presented


def main() -> None:
    parser = argparse.ArgumentParser(description="Stocktaking which remembers and resumes")
    parser.add_argument(
        "message",
        nargs="?",
        help="Message to the agent, without it the stocktaking is continued or started",
    )
    args = parser.parse_args()

    # logs have each operation and metric, without them only warnings are printed
    if getenv_bool("DEBUG_LOGGING", default=False):
        setup_logging("memory", debug=True)

    try:
        run(work(args.message))

    except KeyboardInterrupt:
        print("\nInterrupted, run it again to continue")


main()
