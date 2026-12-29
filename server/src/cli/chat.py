import argparse
import asyncio
import sys
from collections.abc import AsyncIterator
from uuid import UUID

from cli.client import APIClient, ResponseChunk

__all__ = ("run_cli",)


def chat_loop(thread_id: UUID) -> None:
    print(f"\nThread ID: {thread_id} (you can resume thread using `--thread` launch argument)")
    print("\nYou can now chat with the assistant. Type 'quit' to end the conversation.\n")

    while True:
        print("-You-")

        # read outside of the event loop, so Ctrl+C interrupts it right away
        user_input: str = input()

        if user_input.lower() == "quit":
            return

        if not user_input.strip():
            continue

        asyncio.run(
            _print_response(
                APIClient.send_message(
                    thread_id=thread_id,
                    text=user_input,
                )
            )
        )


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

    try:
        chat_loop(thread_id or asyncio.run(APIClient.create_thread()))

    except KeyboardInterrupt, EOFError:  # Ctrl+C and Ctrl+D end the conversation too
        pass

    print("\nGoodbye!")
