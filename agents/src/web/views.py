from collections.abc import Mapping, Sequence
from typing import Annotated, Final

from draive import State
from paive import Endpoint, Node, Target, address, ui, view
from paive.binding import Bounds, FormErrors, Length
from paive.components import Action
from paive.formatting import moment
from paive.markup import Style, Styles, htmx
from paive.pages import ON_READY, on_changed

from features.agents import (
    ARTICLES_TARGET,
    DAYS_BACK,
    MAX_ARTICLES_TARGET,
    MAX_DAYS_BACK,
    MAX_SUBJECT_LENGTH,
    PressReviewArticle,
)
from features.agents.reading import decoded
from web import routes
from web.exchange import (
    EXCHANGE_STYLES,
    TEXT,
    exchange,
    exchange_head,
    exchange_log,
    head_target,
    log_target,
    sources_list,
)
from web.runs import (
    MAX_WORKING,
    Run,
    RunFailed,
    RunFinished,
    RunStopped,
    RunWithoutArticles,
    RunWorking,
)
from web.shown import RUN, Shown, ShownChat, ShownReview, ShownTeam, address_of
from web.team import TEAM, TEAM_STYLES, run_summary, team

__all__ = (
    "RUN_CHANGES",
    "RUN_ENDED",
    "STYLES",
    "TOO_MANY_RUNS",
    "RunForm",
    "run_changes",
    "run_content",
    "run_updates",
    "start",
    "start_form",
)

RUN_CHANGES: Final[str] = "run"  # what is announced when the run changes
RUN_ENDED: Final[str] = "run-ended"  # after which there is nothing more to listen to

_OVERVIEW: Final[Target] = Target(id="overview")
_REVIEW: Final[Target] = Target(id="review")

_BESIDE: Final[Style] = htmx.style(
    display="grid",
    grid_template_columns="minmax(0, 1fr) minmax(0, 1fr)",
    gap="var(--pv-gap)",
    align_items="start",
    media={"(max-width: 899.98px)": {"grid-template-columns": "minmax(0, 1fr)"}},
)
_READING: Final[Style] = htmx.style(max_width="48rem", overflow_wrap="anywhere")
_ARTICLE: Final[Style] = htmx.style(display="grid", gap="0.75rem")

STYLES: Final[Styles] = Styles.of(_BESIDE, _READING, _ARTICLE, TEAM_STYLES, EXCHANGE_STYLES)


# --- starting ---


class RunForm(State):
    subject: Annotated[str, Length(max=MAX_SUBJECT_LENGTH)]
    days_back: Annotated[int, Bounds(min=1, max=MAX_DAYS_BACK)] = DAYS_BACK
    articles_target: Annotated[int, Bounds(min=1, max=MAX_ARTICLES_TARGET)] = ARTICLES_TARGET


TOO_MANY_RUNS: Final[FormErrors] = FormErrors(
    fields={},
    form=f"At most {MAX_WORKING} press reviews are prepared at once - wait for one or stop it.",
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
        href=address_of(run, ShownReview() if isinstance(run.status, RunFinished) else ShownTeam()),
    )


# --- a run ---


def run_changes(run: Run, /) -> Node:
    """Listens for changes of the run, stands next to its content which asks for itself then."""
    return htmx.div(
        hx_sse_connect=address(Endpoint(routes.run_changes, run=str(run.identifier))),
        hx_trigger=ON_READY,
        hx_sse_close=RUN_ENDED,
    )


def run_content(run: Run, shown: Shown, /) -> Node:
    return htmx.div(
        ui.vstack(
            _overview(run, shown),
            _parts(run, shown),
            gap="medium",
        ),
        id=RUN.id,
        hx_get=address(address_of(run, shown, updates=True)),
        hx_trigger=on_changed(RUN_CHANGES),
        hx_sync="this:replace",
        hx_swap="none",
    )


def _parts(run: Run, shown: Shown, /) -> Node:
    match shown:
        case ShownReview():
            return _review(run)

        case ShownChat(call=call):
            return htmx.div(team(run, call), exchange(run, shown), css=_BESIDE)

        case ShownTeam():
            return team(run)


def run_updates(run: Run, shown: Shown, /) -> Node:
    """Parts of the content as they are now, each morphed in its place.

    One by one, as a log follows its end only when it is the one which changes - and a part of
    another agent, picked meanwhile, is left as it is.
    """
    parts: Sequence[Node]
    match shown:
        case ShownReview():
            parts = (_updated(_REVIEW, _review(run)),)

        case ShownTeam():
            parts = (_updated(TEAM, team(run)),)

        case ShownChat(call=call):
            parts = (
                _updated(TEAM, team(run, call)),
                _updated(head_target(call), exchange_head(run, shown)),
                _updated(log_target(call), exchange_log(run, shown)),
            )

    return htmx.fragment(_updated(_OVERVIEW, _overview(run, shown)), *parts)


def _updated(target: Target, content: Node, /) -> Node:
    return htmx.place(target.selector, content, swap="outerMorph")


def _overview(run: Run, shown: Shown, /) -> Node:
    return htmx.div(
        ui.header_bar(
            run.request.subject,
            description=ui.hstack(_run_status(run), run_summary(run), gap="small", wrap=True),
            actions=ui.hstack(
                _run_action(run, shown),
                ui.link_button("New press review", href=routes.start_page),
                gap="small",
                wrap=True,
            ),
        ),
        _run_message(run),
        id=_OVERVIEW.id,
    )


def _run_action(run: Run, shown: Shown, /) -> Node:
    """What to do next stands always at the same place."""
    match run.status, shown:
        case RunWorking(), _:
            return ui.button(
                "Stop",
                Action(endpoint=Endpoint(routes.stop_run, run=str(run.identifier))),
                variant="danger",
            )

        case _, ShownReview():
            return ui.link_button("Show the agents", href=address_of(run, ShownTeam()))

        case RunFinished(), _:
            return ui.link_button(
                "Read the press review",
                href=address_of(run, ShownReview()),
                variant="primary",
            )

        case RunWithoutArticles() | RunFailed() | RunStopped(), _:
            return None


def _review(run: Run, /) -> Node:
    return htmx.div(
        ui.card(
            ui.vstack(*(_article(article) for article in run.status.articles), gap="large"),
        )
        if isinstance(run.status, RunFinished)
        else ui.text("There is no press review yet.", tone="muted"),
        id=_REVIEW.id,
        css=_READING,
    )


def _article(article: PressReviewArticle, /) -> Node:
    return htmx.article(
        ui.heading(decoded(article.title)),
        sources_list(article.sources),
        htmx.p(decoded(article.body), css=TEXT),
        css=_ARTICLE,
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


def _run_message(run: Run, /) -> Node:
    match run.status:
        case RunWorking() | RunFinished():
            return None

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
