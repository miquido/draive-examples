from collections.abc import AsyncGenerator
from uuid import UUID, uuid4

from draive import (
    ConversationEvent,
    ConversationTurn,
    GuardrailsException,
    ModelReasoningChunk,
    Multimodal,
    MultimodalContent,
    Paginated,
    Pagination,
    ctx,
)
from draive.fastapi import StreamResponse
from fastapi import APIRouter
from fastapi.sse import format_sse_event
from pydantic import BaseModel, Field
from starlette.responses import JSONResponse, Response

from api.authorization import JWTAuthorizedAPIRoute
from features.conversation import thread_history, thread_response_stream

__all__ = ("router",)

router = APIRouter(
    prefix="/api/v1",
    route_class=JWTAuthorizedAPIRoute,
)


@router.get(
    path="/conversation/prepare",
    description="Prepare a new conversation thread.",
    tags=["conversation"],
    status_code=200,
    responses={
        200: {
            "description": "Prepare a new conversation thread",
            "content": {"application/json": {"example": '{\n"thread_id": "UUID"\n}'}},
        },
        401: {"description": "Unauthorized"},
        403: {"description": "Forbidden"},
        500: {"description": "Internal server error"},
    },
)
async def prepare() -> Response:
    ctx.log_info("Preparing new conversation thread...")
    ctx.record_info(
        metric="conversation.thread.created",
        value=1,
        kind="counter",
    )
    ctx.log_info("...conversation thread has been created!")
    return JSONResponse(
        status_code=200,
        content={
            "thread_id": str(uuid4()),
        },
    )


class ConversationThreadRequest(BaseModel):
    message: str = Field(description="Content of the user message")


@router.post(
    path="/conversation/{thread_id}/respond",
    description="Respond to a message within conversation thread.",
    tags=["conversation"],
    response_class=StreamResponse,
    responses={
        200: {
            "description": "Server-Sent Events stream of thread message response",
            "content": {
                "text/event-stream": {"example": "event: response\ndata: Hello World!\n\n"}
            },
        },
        401: {"description": "Unauthorized"},
        403: {"description": "Forbidden"},
        500: {"description": "Internal server error"},
    },
)
async def respond(
    thread_id: UUID,
    request: ConversationThreadRequest,
) -> StreamResponse:
    ctx.log_info(f"...responding in thread ({thread_id})...")
    ctx.record_info(
        metric="conversation.thread.message",
        value=1,
        kind="counter",
        attributes={"thread_id": str(thread_id)},
    )

    return StreamResponse(
        _response_events(
            thread_id=thread_id,
            message=request.message,
        ),
        media_type="text/event-stream",
    )


@router.get(
    path="/conversation/{thread_id}",
    description="Access current messages within conversation thread.",
    tags=["conversation"],
    status_code=200,
    responses={
        200: {
            "description": "Page of the most recent thread messages in chronological order,"
            " `pagination_token` accesses the preceding page and is null when there is none",
            "content": {
                "application/json": {
                    "example": '{\n"pagination_token": "UUID",\n'
                    '"messages": [{"role": "user", "content": "Hello!"}]\n}'
                }
            },
        },
        401: {"description": "Unauthorized"},
        403: {"description": "Forbidden"},
        500: {"description": "Internal server error"},
    },
)
async def history(
    thread_id: UUID,
    pagination_token: UUID | None = None,
    limit: int = 32,
) -> Response:
    ctx.log_info(f"Accessing thread ({thread_id}) history...")
    history: Paginated[ConversationTurn] = await thread_history(
        thread_id,
        pagination=Pagination.of(token=pagination_token, limit=limit),
    )
    ctx.log_info(f"...thread ({thread_id}) history has been loaded!")
    return JSONResponse(
        status_code=200,
        content={
            "pagination_token": str(history.token) if history.token is not None else None,
            "messages": [
                {
                    "role": turn.turn,
                    "content": content,
                }
                for turn in history
                # turns made only of tool events or reasoning have no message to present
                if (content := _text_content(turn))
            ],
        },
    )


async def _response_events(
    thread_id: UUID,
    message: Multimodal,
) -> AsyncGenerator[bytes]:
    try:
        async with ctx.closing(
            thread_response_stream(
                thread_id=thread_id,
                message=message,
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
                    # each reasoning item ends with an empty chunk holding only its identifiers
                    if reasoning := chunk.reasoning_chunk.to_str():
                        yield format_sse_event(
                            event="reasoning",
                            data_str=reasoning,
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


def _text_content(turn: ConversationTurn) -> str:
    return "".join(
        element.to_str() for element in turn.content if isinstance(element, MultimodalContent)
    )
