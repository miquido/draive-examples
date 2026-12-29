from collections.abc import AsyncGenerator, Mapping, Sequence
from typing import Final
from uuid import UUID

from draive import ctx
from paive import (
    Endpoint,
    Node,
    ServerEvent,
    event_stream_response,
    fragment_response,
    page,
    read_form_values,
    update,
)
from paive.binding import FormErrors, bind_form
from paive.markup import htmx
from paive.pages import changed
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import Response

from features.agents import PressReviewRequest
from web import views
from web.runs import Preparation, Run, Runs, RunsMemory, TooManyRuns
from web.shown import shown_by

__all__ = (
    "run_changes",
    "run_page",
    "run_updates",
    "start_page",
    "start_run",
    "stop_run",
)

_FORM_LIMIT: Final[int] = 16 * 1024
# The server waits for open responses before it stops the runs, so none is left open for long - the
# page connects again on its own.
_CHANGES_SECONDS: Final[float] = 5


async def start_page(request: Request) -> Response:
    return page("Press review", views.start(_runs().latest()))


async def start_run(request: Request) -> Response:
    values: Mapping[str, Sequence[str]] | None = await read_form_values(request, limit=_FORM_LIMIT)
    if values is None:
        raise HTTPException(413)

    match bind_form(views.RunForm, values, strip=True):
        case FormErrors() as errors:
            return update(views.start_form(values, errors), status_code=422)

        case form:
            try:
                started: Preparation = _runs().start(
                    PressReviewRequest(
                        subject=form.subject,
                        days_back=form.days_back,
                        articles_target=form.articles_target,
                    )
                )

            except TooManyRuns:
                return update(views.start_form(values, views.TOO_MANY_RUNS), status_code=409)

            return update(navigate=Endpoint(run_page, run=str(started.run.identifier)))


async def run_page(request: Request) -> Response:
    """The page of a run - to htmx, which asks when something is picked there, only its content."""
    run: Run = _preparation(request).run
    content: Node = views.run_content(run, shown_by(request, run))
    asked = htmx.request(request)
    if asked is not None and asked.partial:
        return fragment_response(content)

    return page(
        run.request.subject,
        content,
        views.run_changes(run) if run.working else None,
        width="wide",
    )


async def run_updates(request: Request) -> Response:
    run: Run = _preparation(request).run
    return fragment_response(views.run_updates(run, shown_by(request, run)))


async def run_changes(request: Request) -> Response:
    return event_stream_response(_changes(_preparation(request)))


async def _changes(preparation: Preparation, /) -> AsyncGenerator[Node | ServerEvent]:
    # only tells that there is something new - what a page shows depends on the call picked there
    async with ctx.closing(preparation.follow(seconds=_CHANGES_SECONDS)) as states:
        async for state in states:
            yield ServerEvent(name=changed(views.RUN_CHANGES))
            if not state.working:
                yield ServerEvent(name=views.RUN_ENDED)


async def stop_run(request: Request) -> Response:
    _preparation(request).stop()
    return Response(status_code=204)  # the page is told once the agents have stopped


def _runs() -> RunsMemory:
    return ctx.state(Runs).memory


def _preparation(request: Request, /) -> Preparation:
    identifier: UUID = request.path_params["run"]
    preparation: Preparation | None = _runs().preparation(identifier)
    if preparation is None:
        raise HTTPException(404)

    return preparation
