import json
from base64 import b64decode
from binascii import Error as Base64Error
from collections.abc import AsyncGenerator, Iterable
from secrets import compare_digest
from typing import Annotated, Any
from uuid import UUID, uuid4

from draive import (
    ConversationEvent,
    GuardrailsModerationException,
    ModelReasoningChunk,
    ModelToolRequest,
    ModelToolResponse,
    MultimodalContent,
    MultimodalContentPart,
    ResourceContent,
    TextContent,
    ctx,
    getenv_str,
)
from draive.fastapi import StreamResponse
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from starlette.responses import JSONResponse, Response

from chat.config import ChatModel, available_models, model_for
from features.chat import chat_history, chat_stream, delete_thread, list_threads

__all__ = ("router",)


def _authorized(
    x_chat_password: Annotated[str | None, Header()] = None,
) -> None:
    # the password is optional - when not configured the chat is open
    if (password := getenv_str("CHAT_PASSWORD")) and not compare_digest(
        (x_chat_password or "").encode(),
        password.encode(),
    ):
        raise HTTPException(status_code=401, detail="Invalid password")


router = APIRouter(
    prefix="/api/chat",
    tags=["chat"],
    dependencies=(Depends(_authorized),),
)


@router.get(path="/prepare", description="Prepare a new conversation thread.")
async def prepare() -> Response:
    return JSONResponse({"thread_id": str(uuid4())})


@router.get(path="/models", description="Models available for the conversation.")
async def models() -> Response:
    return JSONResponse(
        {
            "models": [
                {
                    "id": model.identifier,
                    "label": model.label,
                    "provider": model.provider,
                    "accepts": list(model.accepts),
                }
                for model in available_models()
            ]
        }
    )


@router.get(path="/threads", description="Conversation threads, the most recent first.")
async def threads() -> Response:
    return JSONResponse({"threads": list(await list_threads())})


@router.get(path="/{thread_id}", description="Conversation thread history.")
async def history(thread_id: UUID) -> Response:
    return JSONResponse({"turns": list(await chat_history(thread_id))})


@router.delete(path="/{thread_id}", description="Delete the conversation thread.", status_code=204)
async def delete(thread_id: UUID) -> Response:
    await delete_thread(thread_id)
    return Response(status_code=204)


class ChatRequest(BaseModel):
    message: str = Field(description="Content of the user message")
    model: str | None = Field(default=None, description="Identifier of the model to respond with")
    attachments: list[str] = Field(
        default_factory=list,
        description="Media (image, audio, video, pdf) or text files as base64 data URIs",
    )


@router.post(path="/{thread_id}", description="Respond to a message, streamed as server events.")
async def respond(thread_id: UUID, request: ChatRequest) -> Response:
    try:
        model: ChatModel = model_for(request.model)
        message: MultimodalContent = MultimodalContent.of(
            request.message,
            *(_attachment(uri, model) for uri in request.attachments),
        )

    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    async def events() -> AsyncGenerator[str]:
        try:
            async for chunk in chat_stream(thread_id, message, model.identifier):
                if (event := _event(chunk)) is not None:
                    yield event

            yield _sse("done", {})

        except GuardrailsModerationException as exc:
            ctx.log_error("Guardrails exception", exception=exc)
            yield _sse("error", {"message": "Response has been blocked due to safety reasons"})

        except Exception as exc:
            ctx.log_error("Responding failed", exception=exc)
            yield _sse("error", {"message": "Unexpected error"})

    return StreamResponse(events(), media_type="text/event-stream")


MAX_ATTACHMENT_SIZE: int = 20 * 1024 * 1024


def _attachment(uri: str, model: ChatModel) -> ResourceContent | str:
    try:
        header, data = uri.split(",", 1)
        mime = header.removeprefix("data:").removesuffix(";base64")
        if len(data) > MAX_ATTACHMENT_SIZE * 4 // 3:
            raise ValueError("Attachment is too large")

        content: bytes = b64decode(data, validate=True)
        if not mime.startswith(tuple(model.accepts)):
            raise ValueError(f"{model.label} does not accept {mime} attachments")

        if mime.startswith("text/"):
            return content.decode()  # plain text files are passed along as text

        return ResourceContent.of(content, mime_type=mime)

    except (Base64Error, ValueError) as exc:
        raise ValueError(str(exc) if "ttachment" in str(exc) else "Invalid attachment") from exc


def _event(chunk: MultimodalContentPart | ModelReasoningChunk | ConversationEvent) -> str | None:
    match chunk:
        case ModelReasoningChunk() as reasoning:
            if text := reasoning.reasoning_chunk.to_str():
                return _sse("reasoning", {"text": text})

            return None  # skip empty chunks

        case ConversationEvent() as event:
            return _event_view(event)

        case TextContent() as text:
            return _sse("text", {"text": text.text})

        case ResourceContent() as resource:
            return _sse("media", {"uri": resource.to_data_uri(), "mime": resource.mime_type})

        case _:
            return None


def _event_view(event: ConversationEvent) -> str | None:
    if event.content is None:
        return _sse("event", {"name": event.event})

    match event.event:
        case "tool_request":
            request = event.content.to_state(ModelToolRequest)
            return _sse(
                "tool_request",
                {
                    "id": request.identifier,
                    "tool": request.tool,
                    "arguments": dict(request.arguments),
                },
            )

        case "tool_response":
            response = event.content.to_state(ModelToolResponse)
            return _sse(
                "tool_response",
                {
                    "id": response.identifier,
                    "tool": response.tool,
                    "status": response.status,
                    "result": response.content.to_str()[:4000],
                },
            )

        case _:
            return _sse("event", {"name": event.event})


def _sse(name: str, data: dict[str, Any] | Iterable[Any]) -> str:
    # json keeps multiline text safe within a single `data` line
    return f"event: {name}\ndata: {json.dumps(data)}\n\n"
