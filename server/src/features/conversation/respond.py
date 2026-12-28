from collections.abc import AsyncGenerator
from uuid import UUID

from draive import (
    Conversation,
    ConversationEvent,
    GuardrailsException,
    GuardrailsSafety,
    ModelReasoningChunk,
    Multimodal,
    Template,
    ctx,
)
from draive.openai import OpenAIResponsesConfig
from draive.postgres import PostgresConversationMemory
from fastapi.sse import format_sse_event

__all__ = ("thread_response_stream",)


async def thread_response_stream(
    thread_id: UUID,
    message: Multimodal,
) -> AsyncGenerator[bytes]:
    try:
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
                    if isinstance(chunk, ConversationEvent):
                        content: str = chunk.content.to_str() if chunk.content is not None else ""
                        yield format_sse_event(
                            event="event",
                            data_str=f"{chunk.event} {content}".rstrip(),
                        )

                    elif isinstance(chunk, ModelReasoningChunk):
                        yield format_sse_event(
                            event="reasoning",
                            data_str=chunk.reasoning_chunk.to_str(),
                        )

                    else:
                        yield format_sse_event(
                            event="response",
                            data_str=chunk.to_str(),
                        )

    except GuardrailsException as exc:
        ctx.log_error(
            "Response guardrails failure",
            exception=exc,
        )
        yield format_sse_event(
            event="response",
            data_str="\nResponse has been blocked due to safety reasons",
        )  # finish without exception - ends the stream

    except Exception as exc:  # cancellation has to propagate, there is no one to respond to
        ctx.log_error(
            "Response exception",
            exception=exc,
        )
        yield format_sse_event(
            event="exception",
            data_str="Unexpected error",
        )  # finish without exception - ends the stream
