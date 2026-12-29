import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from html import unescape
from typing import Final, Literal
from uuid import UUID

from draive import ModelOutput, ModelToolRequest
from paive import Node, Target, ui
from paive.components import GraphLink, GraphNode
from paive.formatting import duration
from paive.markup import Style, htmx

from features.agents import (
    AgentAnswered,
    AgentCall,
    AgentFailed,
    AgentStopped,
    AgentWorking,
    press_review_articles,
)
from features.agents.reading import Topic, read
from web.runs import Run
from web.shown import Shown, ShownChat, showing

__all__ = (
    "TEAM",
    "TEAM_STYLES",
    "agent_name",
    "call_line",
    "call_topic",
    "passed",
    "run_summary",
    "team",
)

TEAM: Final[Target] = Target(id="team")

# Boxes of one size, small enough for a whole team to fit in a window. They stand in columns read
# from the top, in the order the agents were called - paive centers them, which would move all of
# the agents each time one more joins.
_TEAM: Final[Style] = htmx.style(
    when={
        " [data-graph-canvas]": {"column-gap": "2rem", "padding": "2px"},
        " [data-graph-canvas] > div": {"justify-content": "flex-start", "gap": "0.375rem"},
        " [data-graph-node]": {
            "width": "11rem",
            "height": "4.25rem",
            "padding": "0.25rem 0.5rem",
            "font-size": "0.75rem",
            "line-height": "0.9rem",
        },
        " [data-graph-node] > * + *": {"margin-block-start": 0},
        " [data-graph-node] > :first-child": {"font": "inherit", "font-weight": 600},
        " [data-graph-select]": {"min-height": 0, "margin-block": 0},
    },
)
# wider while no chat stands next to it, where the window has room for that
_ALONE: Final[Style] = htmx.style(
    when={
        " [data-graph-canvas]": {"column-gap": "clamp(2rem, 5vw, 4rem)"},
        " [data-graph-node]": {"width": "clamp(11rem, (100vw - 14rem) / 3, 18rem)"},
    },
)
_TOPIC: Final[Style] = htmx.style(
    height="1.8rem",
    overflow="hidden",
    overflow_wrap="anywhere",
)
_LINE: Final[Style] = htmx.style(color="var(--pv-muted)", white_space="nowrap")

type _Tone = Literal["accent", "success", "warning", "error"]

_TONES: Final[Mapping[_Tone, Style]] = {
    "accent": htmx.style(color="var(--pv-accent-fg)", font_weight=500),
    "success": htmx.style(color="var(--pv-ok)", font_weight=500),
    "warning": htmx.style(color="var(--pv-warn)", font_weight=500),
    "error": htmx.style(color="var(--pv-bad)", font_weight=500),
}

# told until there is something more to tell
_DOING: Final[Mapping[str, str]] = {
    "searcher": "Choosing what to search for",
    "curator": "Looking for topics and their sources",
    "chief_editor": "Selecting from the drafts",
}

TEAM_STYLES: Final[Sequence[Style]] = (_TEAM, _ALONE, _TOPIC, _LINE, *_TONES.values())


def team(run: Run, shown: Shown, /) -> Node:
    picked: AgentCall | None = shown.call if isinstance(shown, ShownChat) else None
    topics: Mapping[UUID, str] = _topics(run)
    return htmx.div(
        ui.graph(
            *(
                GraphNode(
                    key=call.identifier.hex,
                    label=agent_name(call),
                    content=htmx.fragment(
                        htmx.div(
                            _short(topics[call.identifier], limit=48 if picked is not None else 80),
                            css=_TOPIC,
                        ),
                        _status_line(call),
                    ),
                    action=showing(run, ShownChat(call=call)),
                )
                for call in run.calls
            ),
            links=[
                GraphLink(start=caller.identifier.hex, end=call.identifier.hex)
                for call in run.calls
                if (caller := run.call(call.callers)) is not None
            ],
            label="Agents",
            id="agents",
            direction="right",
            current=picked.identifier.hex if picked is not None else None,
        ),
        id=TEAM.id,
        css=[_TEAM, *([_ALONE] if picked is None else [])],
    )


def run_summary(run: Run, /) -> str:
    """What was done so far, i.e. 16 agents · 7 searches · 6 drafts · 5 articles · 58 s."""
    done: Sequence[AgentCall] = tuple(
        call for call in run.calls if isinstance(call.status, AgentAnswered)
    )
    ended: datetime | None = max(
        (call.status.ended for call in run.calls if not isinstance(call.status, AgentWorking)),
        default=None,
    )
    counts: Sequence[tuple[int, str]] = (
        (len(run.calls), "agent"),
        (sum(len(_searched(run, call)) for call in run.calls), "search"),
        (sum(call.agent == "writer" for call in done), "draft"),
        (sum(_articles(call) for call in done if call.agent == "manager"), "article"),
    )
    return " · ".join(
        (
            *(_counted(count, name) for count, name in counts if count),
            passed(run.started, None if run.working else ended or run.started),
        )
    )


# --- agents ---


def agent_name(call: AgentCall, /) -> str:
    return call.agent.replace("_", " ").capitalize()


def call_topic(run: Run, call: AgentCall, /) -> str:
    return _topics(run)[call.identifier]


def call_line(call: AgentCall, /) -> tuple[str, _Tone]:
    """Status and time of the call in words."""
    match call.status:
        case AgentWorking():
            return (f"Working · {passed(call.started, None)}", "accent")

        case AgentAnswered(ended=ended):
            return (f"Done · {passed(call.started, ended)}", "success")

        case AgentFailed(ended=ended):
            return (f"Failed · {passed(call.started, ended)}", "error")

        case AgentStopped(ended=ended):
            return (f"Stopped · {passed(call.started, ended)}", "warning")


def passed(started: datetime, ended: datetime | None, /) -> str:
    """Time from the start to the end, until now when there is none."""
    seconds: int = max(round(((ended or datetime.now(UTC)) - started).total_seconds()), 0)
    return f"{seconds} s" if seconds < 60 else duration(seconds)  # noqa: PLR2004


def _short(topic: str, /, *, limit: int) -> str:
    """As much as fits in two lines of a box, all of it is told with the chat."""
    if len(topic) <= limit:
        return topic

    words, _, _ = topic[:limit].rpartition(" ")
    return f"{(words or topic[:limit]).rstrip(' .,;:·')}…"


def _status_line(call: AgentCall, /) -> Node:
    text, tone = call_line(call)
    status, _, rest = text.partition(" ")
    return htmx.div(htmx.span(status, css=_TONES[tone]), " ", rest, css=_LINE)


def _topics(run: Run, /) -> Mapping[UUID, str]:
    """What each of the agents works on, in a few words."""
    searched: Mapping[tuple[UUID, int], str] = _without_shared(
        {
            (call.identifier, index): topic
            for call in run.calls
            for index, topic in enumerate(_searched(run, call))
        }
    )
    return {
        **{call.identifier: _topic(run, call) for call in run.calls},
        **_without_shared(
            {call.identifier: _written_topic(call) for call in run.calls if call.agent == "writer"}
        ),
        **{
            identifier: " · ".join(
                topic for (key, _), topic in searched.items() if key == identifier
            )
            for identifier, _ in searched
        },
    }


def _topic(run: Run, call: AgentCall, /) -> str:
    match call.agent, call.status:
        case "manager", _:
            return run.request.subject

        case "curator", AgentAnswered(answer=answer):
            groups: int = sum(isinstance(block, Topic) for block in read(answer.to_str()))
            return f"Found {_counted(groups, 'topic')}"

        case "chief_editor", AgentAnswered():
            return f"Selected {_counted(_articles(call), 'article')}"

        case agent, _:
            return _DOING.get(agent, "")


def _searched(run: Run, call: AgentCall, /) -> Sequence[str]:
    """Topics of the news searches the agent has asked for."""
    exchange = run.exchange(call)
    return tuple(
        str(block.arguments.get("topic", ""))
        for element in (exchange.context if exchange is not None else ())
        if isinstance(element, ModelOutput)
        for block in element.output
        if isinstance(block, ModelToolRequest) and block.tool == "search_news"
    )


def _articles(call: AgentCall, /) -> int:
    match call.status:
        case AgentAnswered(answer=answer):
            return len(press_review_articles(answer))

        case _:
            return 0


def _written_topic(call: AgentCall, /) -> str:
    # the topic is escaped, tags follow it
    return " ".join(unescape(call.request.to_str().partition("\n<")[0]).split())


_NUMBER: Final[re.Pattern[str]] = re.compile(r"\d+")
_LEADING: Final[re.Pattern[str]] = re.compile(r"^\W+")  # i.e. a dash left of what was shared


def _without_shared[Key](topics: Mapping[Key, str], /) -> Mapping[Key, str]:
    """The topics without the words all of them start with, numbers may differ."""
    words: Sequence[Sequence[str]] = tuple(
        [word.strip(",.:;") for word in _NUMBER.sub("#", topic).casefold().split()]
        for topic in topics.values()
    )
    shared: int = 0
    if len(words) > 1:
        # at least one word is left of each
        for column in zip(*(each[:-1] for each in words), strict=False):
            if len(set(column)) > 1:
                break

            shared += 1

    left: Mapping[Key, str] = {
        key: _LEADING.sub("", " ".join(topic.split()[shared:])) for key, topic in topics.items()
    }
    return {
        # names like eVTOL are left as they are
        key: topic[:1].upper() + topic[1:] if topic.partition(" ")[0].islower() else topic
        for key, topic in left.items()
    }


def _counted(count: int, name: str, /) -> str:
    if count == 1:
        return f"1 {name}"

    return f"{count} {name}{'es' if name.endswith('ch') else 's'}"
