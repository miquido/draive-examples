from uuid import UUID, uuid4

from draive import ConversationTurn, MultimodalContent, Paginated, Pagination, ctx
from draive.fastapi import StreamResponse
from fastapi import APIRouter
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
        thread_response_stream(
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


def _text_content(turn: ConversationTurn) -> str:
    return "".join(
        element.to_str() for element in turn.content if isinstance(element, MultimodalContent)
    )
