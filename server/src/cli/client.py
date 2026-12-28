from collections.abc import AsyncIterator
from typing import Literal
from uuid import UUID

from draive import State
from httpx2 import AsyncClient, EventSource, Response

from cli.config import API_BASE_URL, API_TOKEN
from cli.jwt import generate_jwt_token

__all__ = (
    "APIClient",
    "ResponseChunk",
)


class ResponseChunk(State):
    type: Literal["assistant", "reasoning", "event"]
    content: str


class APIClient:
    @classmethod
    async def create_thread(cls) -> UUID:
        async with AsyncClient(
            base_url=API_BASE_URL,
            headers={"Authorization": f"Bearer {_get_auth_token()}"},
            timeout=60,
        ) as client:
            response: Response = await client.get("/api/v1/conversation/prepare")
            response.raise_for_status()

            return UUID(response.json()["thread_id"])

    @classmethod
    async def send_message(
        cls,
        thread_id: UUID,
        text: str,
    ) -> AsyncIterator[ResponseChunk]:
        async with AsyncClient(
            base_url=API_BASE_URL,
            headers={"Authorization": f"Bearer {_get_auth_token()}"},
            timeout=60,
        ) as client:
            async with client.stream(
                "POST",
                f"/api/v1/conversation/{thread_id}/respond",
                json={"message": text},
            ) as response:
                response.raise_for_status()

                async for event in EventSource(response):
                    match event.event:
                        case "response":
                            yield ResponseChunk(
                                type="assistant",
                                content=event.data,
                            )

                        case "reasoning":
                            yield ResponseChunk(
                                type="reasoning",
                                content=event.data,
                            )

                        case "event":
                            yield ResponseChunk(
                                type="event",
                                content=event.data,
                            )

                        case other:
                            yield ResponseChunk(
                                type="event",
                                content=f"[EVENT {other}] {event.data}",
                            )


def _get_auth_token() -> str:
    if API_TOKEN:
        return API_TOKEN

    return generate_jwt_token()
