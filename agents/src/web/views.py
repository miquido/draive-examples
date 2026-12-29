import re
from collections.abc import Mapping, Sequence, Set
from difflib import get_close_matches
from html import unescape
from typing import Annotated, Final
from uuid import UUID

from draive import MultimodalContent, State
from paive import Endpoint, Node, Target, address, ui, view
from paive.binding import Bounds, FormErrors, Length
from paive.components import Action, GraphLink, GraphNode, GraphStatus
from paive.formatting import duration, moment
from paive.markup import Style, Styles, htmx
from paive.pages import ON_READY, on_changed

from features.agents import (
    ARTICLES_TARGET,
    DAYS_BACK,
    AgentAnswered,
    AgentCall,
    AgentFailed,
    AgentStopped,
    AgentWorking,
)
from web import routes
from web.runs import (
    Run,
    RunFailed,
    RunFinished,
    RunStopped,
    RunWithoutArticles,
    RunWorking,
)

__all__ = (
    "CALL_FIELD",
    "RUN_CHANGES",
    "RUN_ENDED",
    "STYLES",
    "TOO_MANY_RUNS",
    "RunForm",
    "run_changes",
    "run_content",
    "start",
    "start_form",
)

RUN_CHANGES: Final[str] = "run"  # what is announced when the run changes
RUN_ENDED: Final[str] = "run-ended"  # after which there is nothing more to listen to
CALL_FIELD: Final[str] = "call"

_RUN: Final[Target] = Target(id="run")
# agents called many times, told apart by what they were asked for
_NUMEROUS: Final[Set[str]] = {"searcher", "writer"}
_SENTENCE_END: Final[re.Pattern[str]] = re.compile(r"(?<=[a-z0-9)][.!?])\s+(?![a-z0-9])|\n")
# a source listed above an article, its address is not a link in markdown on its own
_SOURCE: Final[re.Pattern[str]] = re.compile(
    r"^(- [^|\n]+ \| )(https?://[^\s()<>\[\]]+)$", re.MULTILINE
)
_MAX_TITLE: Final[int] = 100
_MAX_TEXT: Final[int] = 20_000

_WORKSPACE: Final[Style] = htmx.style(
    display="grid",
    grid_template_columns="minmax(0, 1fr) 24rem",
    gap="var(--pv-gap)",
    align_items="start",
    media={"(max-width: 899.98px)": {"grid-template-columns": "minmax(0, 1fr)"}},
)
# The team stands in columns read from the top, in the order the agents were called - paive centers
# them, which would move all of the agents each time one more joins.
_TEAM: Final[Style] = htmx.style(
    when={
        " [data-graph-canvas]": {"column-gap": "4rem", "padding": "2px"},
        " [data-graph-canvas] > div": {"justify-content": "flex-start", "gap": "1rem"},
        " [data-graph-node]": {"overflow-wrap": "anywhere"},
    },
)
# what the picked agent did stays in sight while the team scrolls - next to it, or below on a phone
_DETAILS: Final[Style] = htmx.style(
    position="sticky",
    top="var(--pv-gap)",
    max_height="calc(100dvh - var(--pv-gap) * 2)",
    overflow="auto",
    padding="1rem",
    background="var(--pv-surface)",
    border="1px solid var(--pv-border)",
    border_radius="var(--pv-radius)",
    overflow_wrap="anywhere",
    media={"(max-width: 899.98px)": {"top": "auto", "bottom": 0, "max-height": "45dvh"}},
)

STYLES: Final[Styles] = Styles.of(_WORKSPACE, _TEAM, _DETAILS)


# --- starting ---


class RunForm(State):
    subject: Annotated[str, Length(max=500)]
    days_back: Annotated[int, Bounds(min=1)] = DAYS_BACK
    articles_target: Annotated[int, Bounds(min=1)] = ARTICLES_TARGET


TOO_MANY_RUNS: Final[FormErrors] = FormErrors(
    fields={},
    form="Two press reviews are being prepared already - wait for one of them or stop it.",
)


def start(runs: Sequence[Run], /) -> Node:
    return htmx.fragment(
        ui.header_bar(
            "Press review",
            description="Prepared by a team of agents, which you can watch at work.",
        ),
        ui.card(start_form()),
        ui.section(
            ui.list_view(*(_run_row(run) for run in runs), label="Latest press reviews"),
            title="Latest",
        )
        if runs
        else None,
    )


@view(name="start")
def start_form(
    sent: Mapping[str, Sequence[str]] | None = None,
    errors: FormErrors | None = None,
    /,
) -> Node:
    return ui.model_form(
        RunForm,
        endpoint=routes.start_run,
        labels={
            "subject": "Subject",
            "days_back": "Days back",
            "articles_target": "Number of articles",
        },
        submit_label="Start",
        value=sent,
        errors=errors,
        autofocus="subject",
    )


def _run_row(run: Run, /) -> Node:
    return ui.list_row(
        run.request.subject,
        description=moment(run.started),
        trailing=_run_status(run),
        href=Endpoint(routes.run_page, run=str(run.identifier)),
    )


# --- a run ---


def run_changes(run: Run, /) -> Node:
    """Listens for changes of the run, stands next to its content which asks for itself then."""
    return htmx.div(
        hx_sse_connect=address(Endpoint(routes.run_changes, run=str(run.identifier))),
        hx_trigger=ON_READY,
        hx_sse_close=RUN_ENDED,
    )


def run_content(run: Run, /, *, picked: str | None) -> Node:
    call: AgentCall | None = next(
        (call for call in run.calls if call.identifier.hex == picked),
        None,
    )
    return htmx.div(
        ui.vstack(
            ui.header_bar(
                run.request.subject,
                description=_run_status(run),
                actions=htmx.fragment(
                    ui.button(
                        "Stop",
                        Action(endpoint=Endpoint(routes.stop_run, run=str(run.identifier))),
                        variant="danger",
                    )
                    if run.working
                    else None,
                    ui.link_button("New press review", href=routes.start_page),
                ),
            ),
            htmx.div(
                htmx.div(_team(run, picked=call), css=_TEAM),
                _call_details(run, call),
                css=_WORKSPACE,
            ),
            ui.section(_run_result(run), title="Result"),
            gap="large",
        ),
        id=_RUN.id,
        hx_get=address(_run_address(run, call)),
        hx_trigger=on_changed(RUN_CHANGES),
        hx_sync="this:replace",
        # morphed, so what is scrolled or focused stays as it is
        hx_swap="outerMorph",
    )


def _run_address(run: Run, call: AgentCall | None, /) -> Endpoint:
    return Endpoint(
        routes.run_page,
        run=str(run.identifier),
        query={CALL_FIELD: call.identifier.hex} if call is not None else {},
    )


def _run_status(run: Run, /) -> Node:
    match run.status:
        case RunWorking():
            return ui.badge("Working", tone="accent")

        case RunFinished():
            return ui.badge("Done", tone="success")

        case RunWithoutArticles():
            return ui.badge("No articles", tone="warning")

        case RunFailed():
            return ui.badge("Failed", tone="error")

        case RunStopped():
            return ui.badge("Stopped", tone="warning")


def _run_result(run: Run, /) -> Node:
    match run.status:
        case RunWorking():
            return ui.text("The press review will be here once it is done.", tone="muted")

        case RunFinished(review=review):
            return ui.card(ui.markdown(_SOURCE.sub(r"\1[\2](\2)", review)))

        case RunWithoutArticles():
            return ui.message(
                "No article was left - try another subject or more days back.", tone="warning"
            )

        case RunFailed():
            return ui.message(
                "Preparing the press review failed, the log of the server tells why.", tone="error"
            )

        case RunStopped():
            return ui.message("The press review was stopped.", tone="warning")


# --- agents ---


def _team(run: Run, /, *, picked: AgentCall | None) -> Node:
    known: Mapping[UUID, AgentCall] = {call.identifier: call for call in run.calls}
    return ui.graph(
        *(
            GraphNode(
                key=call.identifier.hex,
                label=_call_title(run, call),
                status=_call_status(call),
                description=_call_description(call),
                action=Action(
                    endpoint=_run_address(run, call),
                    target=_RUN,
                    swap="outerMorph",
                    push_url=True,
                ),
            )
            for call in run.calls
        ),
        links=[
            GraphLink(start=caller.hex, end=call.identifier.hex)
            for call in run.calls
            # the closest one, calls of agents which are not observed are left out
            if (caller := next((key for key in reversed(call.callers) if key in known), None))
        ],
        label="Agents",
        id="team",
        direction="right",
        current=picked.identifier.hex if picked is not None else None,
    )


def _call_title(run: Run, call: AgentCall, /) -> str:
    if call.agent not in _NUMEROUS:
        return call.agent.replace("_", " ").capitalize()

    # models often start all of the requests alike - what no other one says is what it is about
    others: Set[str] = {
        sentence
        for other in run.calls
        if other.agent == call.agent and other.identifier != call.identifier
        for sentence in _request_sentences(other)
    }
    sentences: Sequence[str] = _request_sentences(call) or (call.agent,)
    title: str = next(
        (
            sentence
            for sentence in sentences
            if not get_close_matches(sentence, others, n=1, cutoff=0.9)
        ),
        sentences[0],
    )
    return title if len(title) <= _MAX_TITLE else f"{title[:_MAX_TITLE]}…"


def _request_sentences(call: AgentCall, /) -> Sequence[str]:
    # the topic of a writer is escaped, tags follow it
    text: str = unescape(call.request.to_str().partition("\n<")[0])
    return tuple(part.strip() for part in _SENTENCE_END.split(text) if part.strip())


def _call_status(call: AgentCall, /) -> GraphStatus:
    match call.status:
        case AgentWorking():
            return GraphStatus(text="Working", tone="accent")

        case AgentAnswered():
            return GraphStatus(text="Done", tone="success")

        case AgentFailed():
            return GraphStatus(text="Failed", tone="error")

        case AgentStopped():
            return GraphStatus(text="Stopped", tone="warning")


def _call_description(call: AgentCall, /) -> str | None:
    agent: str | None = call.agent if call.agent in _NUMEROUS else None  # the title tells others
    match call.status:
        case AgentWorking():
            return agent

        case AgentAnswered(ended=ended) | AgentFailed(ended=ended) | AgentStopped(ended=ended):
            took: str = duration((ended - call.started).total_seconds())
            return f"{agent}, {took}" if agent is not None else took


def _call_details(run: Run, call: AgentCall | None, /) -> Node:
    if call is None:
        return htmx.aside(
            ui.text("Pick an agent to see what it was asked and answered.", tone="muted"),
            css=_DETAILS,
        )

    return htmx.aside(
        ui.section(
            ui.section(_content(call.request, label="Asked"), title="Asked", heading_level=3),
            ui.section(_call_answer(call), title="Answered", heading_level=3),
            title=_call_title(run, call),
            description=_call_description(call),
        ),
        id=f"call-{call.identifier.hex}",  # another one starts from its top
        aria_label="Picked agent",
        css=_DETAILS,
    )


def _call_answer(call: AgentCall, /) -> Node:
    match call.status:
        case AgentWorking():
            return ui.text("Nothing yet, it is working.", tone="muted")

        case AgentAnswered(answer=answer):
            return _content(answer, label="Answered")

        case AgentFailed():
            return ui.message("It failed, the log of the server tells why.", tone="error")

        case AgentStopped():
            return ui.message("It was stopped before it answered.", tone="warning")


def _content(content: MultimodalContent, /, *, label: str) -> Node:
    text: str = content.to_str()
    if len(text) > _MAX_TEXT:
        text = f"{text[:_MAX_TEXT]}\n… and {len(text) - _MAX_TEXT} more characters"

    return ui.code_block(text, label=label)
