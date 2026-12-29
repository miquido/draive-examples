import re
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from datetime import UTC, datetime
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
    chief_editor_agent,
    curator_agent,
    manager_agent,
    press_review_articles,
    searcher_agent,
    writer_agent,
)
from features.agents.reading import Topic, decoded, read
from features.tools import search_news
from web.runs import Run
from web.shown import ShownChat, showing

__all__ = (
    "TEAM",
    "TEAM_STYLES",
    "agent_name",
    "call_status",
    "call_time",
    "call_topic",
    "passed",
    "run_summary",
    "shortened",
    "team",
    "without_lead",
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
    searcher_agent.identity.name: "Choosing what to search for",
    curator_agent.identity.name: "Looking for topics and their sources",
    chief_editor_agent.identity.name: "Selecting from the drafts",
}

TEAM_STYLES: Final[Sequence[Style]] = (_TEAM, _ALONE, _TOPIC, _LINE, *_TONES.values())


def team(run: Run, picked: AgentCall | None = None, /) -> Node:
    topics: Mapping[UUID, str] = _topics(run)
    return htmx.div(
        ui.graph(
            *(
                GraphNode(
                    key=call.identifier.hex,
                    label=agent_name(call),
                    content=htmx.fragment(
                        htmx.div(
                            shortened(
                                topics[call.identifier], limit=48 if picked is not None else 80
                            ),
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
    ended: datetime | None = max(
        (call.status.ended for call in run.calls if not isinstance(call.status, AgentWorking)),
        default=None,
    )
    counts: Sequence[tuple[int, str]] = (
        (len(run.calls), "agent"),
        (sum(len(_searched(run, call)) for call in run.calls), "search"),
        (_articles(run, writer_agent.identity.name), "draft"),
        (_articles(run, manager_agent.identity.name), "article"),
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


def call_status(call: AgentCall, /) -> tuple[str, _Tone]:
    match call.status:
        case AgentWorking():
            return ("Working", "accent")

        case AgentAnswered():
            return ("Done", "success")

        case AgentFailed():
            return ("Failed", "error")

        case AgentStopped():
            return ("Stopped", "warning")


def call_time(call: AgentCall, /) -> str:
    return passed(
        call.started, None if isinstance(call.status, AgentWorking) else call.status.ended
    )


def passed(started: datetime, ended: datetime | None, /) -> str:
    """Time from the start to the end, until now when there is none."""
    seconds: int = max(round(((ended or datetime.now(UTC)) - started).total_seconds()), 0)
    return f"{seconds} s" if seconds < 60 else duration(seconds)  # noqa: PLR2004


def shortened(text: str, /, *, limit: int) -> str:
    if len(text) <= limit:
        return text

    words, _, _ = text[:limit].rpartition(" ")
    return f"{(words or text[:limit]).rstrip(' .,;:·')}…"


def _status_line(call: AgentCall, /) -> Node:
    status, tone = call_status(call)
    return htmx.div(htmx.span(status, css=_TONES[tone]), f" · {call_time(call)}", css=_LINE)


def _topics(run: Run, /) -> Mapping[UUID, str]:
    """What each of the agents works on, in a few words."""
    searched: Mapping[tuple[UUID, int], str] = without_lead(
        {
            (call.identifier, index): topic
            for call in run.calls
            for index, topic in enumerate(_searched(run, call))
        },
        subject=run.request.subject,
    )
    return {
        **{call.identifier: _topic(run, call) for call in run.calls},
        **without_lead(
            {
                call.identifier: topic
                for call in run.calls
                if call.agent == writer_agent.identity.name and (topic := _written_topic(call))
            },
            subject=run.request.subject,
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
        case manager_agent.identity.name, _:
            return run.request.subject

        case curator_agent.identity.name, AgentAnswered(answer=answer):
            groups: int = sum(isinstance(block, Topic) for block in read(answer.to_str()))
            return f"Found {_counted(groups, 'topic')}"

        case chief_editor_agent.identity.name, AgentAnswered(answer=answer):
            return f"Selected {_counted(len(press_review_articles(answer)), 'article')}"

        case agent, _:
            return _DOING.get(agent, "No topic was given")


def _searched(run: Run, call: AgentCall, /) -> Sequence[str]:
    """Topics of the news searches the agent has asked for."""
    exchange = run.exchange(call)
    return tuple(
        " ".join(str(block.arguments.get("topic", "")).split()) or "No topic"
        for element in (exchange.context if exchange is not None else ())
        if isinstance(element, ModelOutput)
        for block in element.output
        if isinstance(block, ModelToolRequest) and block.tool == search_news.name
    )


def _articles(run: Run, agent: str, /) -> int:
    """How many usable articles all calls of the agent gave."""
    return sum(
        len(press_review_articles(call.status.answer))
        for call in run.calls
        if call.agent == agent and isinstance(call.status, AgentAnswered)
    )


def _written_topic(call: AgentCall, /) -> str:
    # tags follow the topic
    return " ".join(decoded(call.request.to_str().partition("\n<")[0]).split())


_LEAD_END: Final[re.Pattern[str]] = re.compile(r": | [\u2014\u2013-] ")


def without_lead[Key](topics: Mapping[Key, str], /, *, subject: str) -> Mapping[Key, str]:
    """The topics without what all of them start with - the subject of the press review or words
    before a colon or a dash, which may be numbered in the order of the topics."""
    if len(topics) < 2:  # noqa: PLR2004
        return topics

    # a capital letter after it may continue a name, i.e. AI and AI Act
    about: re.Pattern[str] = re.compile(rf"(?i:{re.escape(' '.join(subject.split()))}) (?=[a-z])")
    if all(about.match(topic) for topic in topics.values()):
        topics = {key: about.sub("", topic, count=1) for key, topic in topics.items()}

    parts: Mapping[Key, Sequence[str]] = {
        key: _LEAD_END.split(topic, maxsplit=1) for key, topic in topics.items()
    }
    leads: AbstractSet[str] = {
        lead.casefold().removesuffix(f" {number}")
        for number, (lead, *_) in enumerate(parts.values(), start=1)
    }
    if len(leads) > 1 or any(len(part) == 1 for part in parts.values()):
        return topics

    return {key: rest for key, (_, rest) in parts.items()}


def _counted(count: int, name: str, /) -> str:
    if count == 1:
        return f"1 {name}"

    return f"{count} {name}{'es' if name.endswith('ch') else 's'}"
