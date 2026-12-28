from uuid import UUID

from paive import update
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import Response

from chat import routes, views
from features.chat import delete_thread, list_threads

__all__ = (
    "remove_thread",
    "threads",
)


async def threads(request: Request) -> Response:
    """The list of conversations and the heading, both named after the first message."""
    current: UUID = _current(request)
    listed = await list_threads()
    return update(
        views.thread_list(listed, current=current),
        views.conversation_heading(views.conversation_title(listed, current=current)),
    )


async def remove_thread(request: Request) -> Response:
    thread: UUID = request.path_params["thread"]
    current: UUID = _current(request)
    await delete_thread(thread)
    if thread == current:
        return update(navigate=routes.new_conversation)

    return update(views.thread_list(await list_threads(), current=current))


def _current(request: Request, /) -> UUID:
    try:
        return UUID(request.query_params["current"])

    except (KeyError, ValueError) as exc:
        raise HTTPException(404) from exc
