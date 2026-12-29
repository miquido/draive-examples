from typing import Final

from draive import State
from paive import Endpoint, Target
from paive.components import Action
from starlette.requests import Request

from features.agents import AgentCall
from web import routes
from web.runs import Run

__all__ = (
    "RUN",
    "Shown",
    "ShownChat",
    "ShownReview",
    "ShownTeam",
    "address_of",
    "showing",
    "shown_by",
)

RUN: Final[Target] = Target(id="run")


class ShownTeam(State):
    pass


class ShownChat(State):
    """The team with the chat of one of the agents next to it."""

    call: AgentCall
    raw: bool = False  # exactly as it was written, instead of made readable


class ShownReview(State):
    pass


# what the page of a run shows, told by its address - so it stays after a reload
type Shown = ShownTeam | ShownChat | ShownReview


def shown_by(request: Request, run: Run, /) -> Shown:
    if "review" in request.query_params:
        return ShownReview()

    picked: str | None = request.query_params.get("call")
    call: AgentCall | None = next(
        (call for call in run.calls if call.identifier.hex == picked),
        None,
    )
    if call is None:
        return ShownTeam()

    return ShownChat(call=call, raw="raw" in request.query_params)


def address_of(run: Run, shown: Shown, /, *, updates: bool = False) -> Endpoint:
    query: dict[str, str]
    match shown:
        case ShownTeam():
            query = {}

        case ShownReview():
            query = {"review": "1"}

        case ShownChat(call=call, raw=raw):
            query = {"call": call.identifier.hex, **({"raw": "1"} if raw else {})}

    return Endpoint(
        routes.run_updates if updates else routes.run_page,
        run=str(run.identifier),
        query=query,
    )


def showing(run: Run, shown: Shown, /) -> Action:
    # morphed, so what is scrolled or focused stays as it is
    return Action(
        endpoint=address_of(run, shown),
        target=RUN,
        swap="outerMorph",
        push_url=True,
    )
