import json
from collections.abc import AsyncGenerator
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
    MultimodalContent,
    Paginated,
    Pagination,
    TemplatesRepository,
    TextContent,
    ctx,
)
from draive.openai import OpenAIResponsesConfig
from httpx2 import AsyncClient, MockTransport, Request, Response

from api.routes.conversation import routes
from cli import client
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
    *chunks: TextContent | ModelReasoningChunk | Exception,
) -> list[tuple[str, str]]:
    """Chunks received by the CLI client for the model output streamed by the server."""

    async def generating(**_: Any) -> AsyncGenerator[Any]:
        for chunk in chunks:
            if isinstance(chunk, Exception):
                raise chunk

            yield chunk

    def prepare(thread: UUID) -> ConversationMemory:
        return ConversationMemory.volatile()

    async def respond_request(request: Request) -> Response:
        return Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=respond.thread_response_stream(
                thread_id=THREAD,
                message=json.loads(request.content)["message"],
            ),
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
