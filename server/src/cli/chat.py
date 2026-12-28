import argparse
import asyncio
import sys
import traceback
from collections.abc import AsyncIterator
from uuid import UUID

from draive import ctx

from cli.client import APIClient, ResponseChunk

__all__ = ("run_cli",)


async def chat_loop(thread_id: UUID) -> None:
    print(f"\nThread ID: {thread_id} (you can resume thread using `--thread` launch argument)")
    print("\nYou can now chat with the assistant. Type 'quit' to end the conversation.\n")

    while True:
        try:
            print("-You-")

            user_input: str = input()

            if user_input.lower() == "quit":
                print("\nGoodbye!")
                sys.exit(0)

            if not user_input.strip():
                continue

            await _print_response(
                APIClient.send_message(
                    thread_id=thread_id,
                    text=user_input,
                )
            )

        except KeyboardInterrupt:
            print("\nGoodbye!")
            sys.exit(0)

        except Exception as exc:
            print(f"\nError: {exc}")
            traceback.print_exc()
            sys.exit(-1)


async def _print_response(chunks: AsyncIterator[ResponseChunk]) -> None:
    print("\n-Assistant-")
    previous: str = "assistant"
    async for chunk in chunks:
        match chunk.type:
            case "event":  # each one is complete, others are parts of a longer text
                print("\n| ", end="")

            case "reasoning" if previous != "reasoning":
                print("\n> ", end="")

            case "assistant" if previous != "assistant":
                print("\n---\n", end="")

            case _:
                pass

        print(chunk.content, end="", flush=True)
        previous = chunk.type

    print("\n")


async def _run_cli(thread_id: UUID | None = None) -> None:
    async with ctx.scope("cli"):
        if not thread_id:
            thread_id = await APIClient.create_thread()

        await chat_loop(thread_id)


def run_cli() -> None:
    parser = argparse.ArgumentParser(
        description="Conversation CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--thread",
        type=str,
        help="Resume an existing thread by providing its ID",
    )

    args = parser.parse_args()

    thread_id = None
    if args.thread:
        try:
            thread_id = UUID(args.thread)

        except ValueError:
            print(f"Invalid thread ID format: {args.thread}")
            sys.exit(1)

    asyncio.run(_run_cli(thread_id))
