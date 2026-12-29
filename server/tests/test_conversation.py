import json
import sys
from collections.abc import AsyncGenerator, AsyncIterator
from functools import partial
from typing import Any
from uuid import UUID, uuid4

import pytest
from draive import (
    ConfigurationRepository,
    ConversationAssistantTurn,
    ConversationEvent,
    ConversationMemory,
    ConversationTurn,
    ConversationUserTurn,
    GenerativeModel,
    GuardrailsSafety,
    ModelReasoning,
    ModelReasoningChunk,
    ModelToolRequest,
    MultimodalContent,
    Paginated,
    Pagination,
    TemplatesRepository,
    TextContent,
    ctx,
)
from draive.openai import OpenAIResponsesConfig
from httpx2 import AsyncClient, MockTransport, Request, Response

from api.routes import conversation as routes
from cli import chat, client
from features.conversation import respond

THREAD: UUID = uuid4()


@pytest.mark.asyncio
async def test_history_presents_text_messages_with_pagination_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token: UUID = uuid4()
    turns: tuple[ConversationTurn, ...] = (
        ConversationUserTurn.of(MultimodalContent.of("Hello\nthere")),
        ConversationAssistantTurn.of(ConversationEvent.of("tool_event")),
        ConversationAssistantTurn.of(
            ModelReasoning.of("thinking"),
            MultimodalContent.of("Hi, "),
            ConversationEvent.of("tool_event"),
            MultimodalContent.of("human!"),
        ),
    )

    async def thread_history(
        thread: UUID,
        pagination: Pagination,
    ) -> Paginated[ConversationTurn]:
        return Paginated(turns, pagination=pagination.with_token(token))

    monkeypatch.setattr(routes, "thread_history", thread_history)

    async with ctx.scope("test"):
        response = await routes.history(THREAD)

    assert json.loads(bytes(response.body)) == {
        "pagination_token": str(token),
        "messages": [
            {"role": "user", "content": "Hello\nthere"},
            {"role": "assistant", "content": "Hi, human!"},
        ],
    }


async def _streamed(
    monkeypatch: pytest.MonkeyPatch,
    *chunks: TextContent | ModelReasoningChunk | ModelToolRequest | Exception,
) -> list[tuple[str, str]]:
    """Chunks received by the CLI client for the model output streamed by the server."""

    remaining = iter(chunks)

    async def generating(**_: Any) -> AsyncGenerator[Any]:
        for chunk in remaining:
            if isinstance(chunk, Exception):
                raise chunk

            yield chunk
            if isinstance(chunk, ModelToolRequest):
                return  # goes on in the next completion, after the tool

    def prepare(thread: UUID) -> ConversationMemory:
        return ConversationMemory.volatile()

    async def respond_request(request: Request) -> Response:
        response = await routes.respond(
            THREAD,
            routes.ConversationThreadRequest.model_validate_json(request.content),
        )
        return Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=response.body_iterator,
        )

    monkeypatch.setattr(respond.PostgresConversationMemory, "prepare", prepare)
    monkeypatch.setattr(client, "API_TOKEN", "token")
    monkeypatch.setattr(
        client,
        "AsyncClient",
        partial(AsyncClient, transport=MockTransport(respond_request)),
    )

    async with ctx.scope(
        "test",
        GenerativeModel(generating=generating),
        GuardrailsSafety("redacting"),
        ConfigurationRepository.volatile(
            **{"conversation-response": OpenAIResponsesConfig(model="test")}
        ),
        TemplatesRepository.volatile(**{"conversation-response-instructions": "Help."}),
    ):
        return [
            (chunk.type, chunk.content)
            async for chunk in client.APIClient.send_message(THREAD, "Hello")
        ]


@pytest.mark.asyncio
async def test_response_stream_preserves_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert await _streamed(
        monkeypatch,
        ModelReasoningChunk.of(TextContent.of("first\nsecond")),
        # draive ends each reasoning item with a chunk holding only its identifiers
        ModelReasoningChunk.of(TextContent.of("")),
        TextContent.of("Stub "),
        TextContent.of("answer."),
        TextContent.of("\n\n"),
        TextContent.of("  literal \\n kept\u2028"),
    ) == [
        ("reasoning", "first\nsecond"),
        ("assistant", "Stub "),
        ("assistant", "answer."),
        ("assistant", "\n\n"),
        ("assistant", "  literal \\n kept\u2028"),
    ]


@pytest.mark.asyncio
async def test_response_stream_reports_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert await _streamed(
        monkeypatch,
        TextContent.of("Partial"),
        RuntimeError("failure"),
    ) == [
        ("assistant", "Partial"),
        ("event", "[EVENT exception] Unexpected error"),
    ]


@pytest.mark.asyncio
async def test_response_stream_names_tool_events(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request, response, answer = await _streamed(
        monkeypatch,
        ModelToolRequest.of("1", tool="missing"),
        TextContent.of("Done"),
    )

    assert request[0] == response[0] == "event"
    assert request[1].startswith("tool_request {")
    assert response[1].startswith("tool_response {")
    assert answer == ("assistant", "Done")


@pytest.mark.asyncio
async def test_cli_prints_each_event_in_its_own_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    async def chunks() -> AsyncIterator[client.ResponseChunk]:
        yield client.ResponseChunk(type="reasoning", content="Let me ")
        yield client.ResponseChunk(type="reasoning", content="check")
        yield client.ResponseChunk(type="event", content="tool_request")
        yield client.ResponseChunk(type="event", content="tool_response")
        yield client.ResponseChunk(type="assistant", content="It is ")
        yield client.ResponseChunk(type="assistant", content="noon")

    await chat._print_response(chunks())

    assert capsys.readouterr().out == (
        "\n-Assistant-\n\n> Let me check\n| tool_request\n| tool_response\n---\nIt is noon\n\n"
    )


def test_cli_exits_cleanly_at_end_of_input(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def end_of_input() -> str:
        raise EOFError

    monkeypatch.setattr(sys, "argv", ["cli", "--thread", str(THREAD)])
    monkeypatch.setattr("builtins.input", end_of_input)

    chat.run_cli()

    assert capsys.readouterr().out.endswith("-You-\n\nGoodbye!\n")
