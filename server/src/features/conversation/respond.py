from collections.abc import AsyncGenerator
from uuid import UUID

from draive import (
    Conversation,
    ConversationOutputChunk,
    GuardrailsSafety,
    Multimodal,
    Template,
    ctx,
)
from draive.openai import OpenAIResponsesConfig
from draive.postgres import PostgresConversationMemory

__all__ = ("thread_response_stream",)


async def thread_response_stream(
    thread_id: UUID,
    message: Multimodal,
) -> AsyncGenerator[ConversationOutputChunk]:
    async with ctx.scope(
        "thread_response_stream",
        # the model and instructions are read from the repositories of the server context, so
        # they may be changed without deploying it again
        await OpenAIResponsesConfig.load(
            identifier="conversation-response",
            required=True,
        ),
    ):
        # closed also when the client disconnects, which stops the model and its tools
        async with ctx.closing(
            Conversation.completion(
                instructions=Template.of("conversation-response-instructions"),
                # stores the message and its response once the response is complete
                memory=PostgresConversationMemory.prepare(thread=thread_id),
                message=(await GuardrailsSafety.sanitize(message)).content,
            )
        ) as stream:
            async for chunk in stream:
                yield chunk
