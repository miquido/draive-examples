"""The web application with the whole team at work, only the model and the web are replaced."""

import asyncio
import json
import re
import time
from asyncio import Barrier, CancelledError, Event, Semaphore, Task, create_task
from collections.abc import AsyncGenerator, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from html import escape, unescape
from typing import Any
from uuid import uuid4

import pytest
from draive import (
    GenerativeModel,
    HTTPClient,
    HTTPResponse,
    ModelInput,
    ModelOutput,
    ModelToolRequest,
    MultimodalContent,
    TextContent,
    ctx,
)
from draive.starlette import ServerContext
from paive.markup import render
from paive.pages import changed
from starlette.testclient import TestClient

from features.agents import (
    AgentAnswered,
    AgentCall,
    AgentExchange,
    AgentWorking,
    PressReviewRequest,
    manager_agent,
    press_review_articles,
)
from features.agents.reading import Block, Draft, Plain, Source, Sources, Topic, read
from features.agents.writer import WRITER_INSTRUCTIONS
from integrations.tavily import TavilyConfig, tavily
from web.application import web_application
from web.exchange import exchange_log
from web.runs import MAX_KEPT, Preparation, Run, Runs, RunsMemory
from web.shown import ShownChat
from web.team import passed, without_lead
from web.views import RUN_CHANGES, RUN_ENDED, STYLES

BASE_URL = "http://127.0.0.1"
HOSTILE = "<script>alert('moon')</script> & more"
SECRET = "sk-secret"
SEARCH = "Search the news of the last 30 days."
ADDRESS = "https://news.example/moon_(probe)?id=1&copy=2"
PAGE = "The probe has landed on the far side of the moon. " * 500 + "This is where the page ends."
DRAFT = (
    "<article><used_sources><source><url>https://news.example/1</url>"
    "<published_at>2026-06-23</published_at></source>"
    f"<source><url>{escape(ADDRESS)}</url></source></used_sources>"
    "<source><url>javascript:alert(1)</url></source>"
    f"<title>{escape(HOSTILE)}</title><body>It has landed.</body></article>"
)
ENDLESS = "It has not landed yet. " * 10_000
INVALID = "<article><title>Invalid source</title><body></body></article>"


def _call(tool: str, **arguments: Any) -> ModelToolRequest:
    return ModelToolRequest.of(uuid4().hex, tool=tool, arguments=arguments)


def _writing(topic: str) -> ModelToolRequest:
    return _call(
        "write_article",
        topic=topic,
        words=100,
        sources=[{"url": "https://news.example/1", "published_at": "2026-06-23"}],
    )


class Team:
    """Answers in place of the model for all of the agents, recognized by their instructions.

    The curator asks two searchers at once, the manager two writers, one of which fails. A subject
    of "waiting" keeps the searchers waiting, "empty" leaves no article and "broken" fails it all,
    "odd" calls a tool without a name, "sourceless" has nothing to write from and "endless" gives
    a very long article.
    """

    def __init__(self) -> None:
        # passed only by agents which work at the same time
        self.searching: Barrier = Barrier(2)
        self.writing: Barrier = Barrier(2)
        self.waiting: Semaphore = Semaphore(0)  # released by each searcher which waits
        self.cancelled: int = 0

    def model(self) -> GenerativeModel:
        return GenerativeModel(generating=self._generating)

    async def searchers_waiting(self) -> None:
        for _ in range(2):
            await self.waiting.acquire()

    async def _generating(
        self, *, instructions: str, context: Sequence[Any], **_: Any
    ) -> AsyncGenerator[Any]:
        asked: str = str(context[0])
        turn: int = sum(isinstance(element, ModelInput) for element in context)
        answer: Sequence[Any]
        if "Manage press review" in instructions:
            answer = self._manager(asked, turn)

        elif "Prepare and group" in instructions:
            answer = self._curator(asked, turn)

        elif "Search for recent" in instructions:
            answer = await self._searcher(asked)

        elif "Prepare an article" in instructions:
            answer = await self._writer(asked)

        else:
            answer = (TextContent.of(f"<selected_articles>{DRAFT}</selected_articles>"),)

        for part in answer:
            yield part

    def _manager(self, asked: str, turn: int) -> Sequence[Any]:
        if "broken" in asked:
            raise RuntimeError(SECRET)

        if "empty" in asked:
            return (TextContent.of("<selected_articles></selected_articles>"),)

        if "endless" in asked:
            return (TextContent.of(DRAFT.replace("It has landed.", ENDLESS)),)

        match turn:
            case 1:
                subject: str = next((kind for kind in ("waiting", "odd") if kind in asked), "moon")
                return (_call("agent_curator_send", message=subject),)

            case 2:
                if "sourceless" in asked:
                    return (_writing("Sourceless"),)

                return (_writing(HOSTILE), _writing("Failing topic"))

            case _:
                return (_call("agent_chief_editor_handover", message=DRAFT),)

    def _curator(self, asked: str, turn: int) -> Sequence[Any]:
        if turn > 1:
            return (TextContent.of("<topics></topics>"),)

        subject: str = next((kind for kind in ("waiting", "odd") if kind in asked), "moon")
        return (
            _call("agent_searcher_send", message=f"{SEARCH} {HOSTILE}\n{subject}"),
            _call("agent_searcher_send", message=f"{SEARCH} Moon water\n{subject}"),
        )

    async def _searcher(self, asked: str) -> Sequence[Any]:
        await self.searching.wait()
        if "waiting" in asked:
            self.waiting.release()
            try:
                await Event().wait()

            finally:
                self.cancelled += 1

        if "odd" in asked:
            return (
                ModelToolRequest.of("odd-1", tool=" ", arguments={"_": " "}),
                _call("search_news", topic=" ", published=None),
            )

        if "Moon water" in asked:
            return (
                _call("search_news", topic="Moon: eVTOL"),
                _call("search_news", topic="Moon: ice"),
            )

        return (_call("search_news", topic=f"Moon: {HOSTILE}"),)

    async def _writer(self, asked: str) -> Sequence[Any]:
        if "Sourceless" in asked:
            return (TextContent.of(INVALID),)

        await self.writing.wait()
        if "Failing topic" in asked:
            raise RuntimeError(SECRET)

        return (TextContent.of(DRAFT),)


async def _web(method: str, /, *, url: str, **_: Any) -> HTTPResponse:
    if url == "https://api.tavily.com/search":
        found: Sequence[Mapping[str, str]] = (
            {"title": f"Found {HOSTILE}", "url": "https://news.example/1", "content": "Landed"},
            {"title": "Disguised", "url": "javascript:alert(1)", "content": ""},
        )
        return HTTPResponse(
            status_code=200, headers={}, body=json.dumps({"results": found}).encode()
        )

    return HTTPResponse(
        status_code=200,
        headers={"content-type": "text/html"},
        body=f"<html><body><article><p>{PAGE}</p></article></body></html>".encode(),
    )


async def _record(calls: AsyncGenerator[AgentCall], recorded: list[AgentCall]) -> None:
    async for call in calls:
        recorded.append(call)


def _state(team: Team) -> tuple[Any, ...]:
    return (
        team.model(),
        HTTPClient(requesting=_web),
        TavilyConfig(api_key="test"),
        tavily(),
    )


def _client(team: Team) -> TestClient:
    return TestClient(
        web_application(ServerContext(STYLES, *_state(team), disposables=(RunsMemory(),))),
        base_url=BASE_URL,
        headers={"Origin": BASE_URL},
    )


def _start(client: TestClient, subject: str) -> str:
    """Address of the run started with the form."""
    response = client.post("/runs", data={"subject": subject}, headers={"HX-Request": "true"})
    assert response.status_code == 200
    # the latest one is listed first
    found = re.search(r"(runs/[0-9a-f-]{36})", client.get("/").text)
    assert found is not None
    return f"/{found[1]}"


def _ended(client: TestClient, run: str) -> str:
    """The page of the run after it ended, told by the stream of its changes."""
    changes: str = client.get(f"{run}/changes").text
    assert f"event: {changed(RUN_CHANGES)}\n" in changes
    assert f"event: {RUN_ENDED}\n" in changes
    return client.get(run).text


# --- activity of the agents ---


@pytest.mark.asyncio
async def test_calls_of_agents_tell_who_called_whom() -> None:
    events: list[AgentCall] = []
    async with ctx.scope("test", *_state(Team()), isolated=True):
        ctx.spawn(_record, ctx.subscribe(AgentCall), events)
        async for _ in manager_agent.call(input="moon"):
            pass

    started: Mapping[Any, AgentCall] = {
        event.identifier: event for event in events if isinstance(event.status, AgentWorking)
    }
    ended: Mapping[Any, AgentCall] = {
        event.identifier: event for event in events if not isinstance(event.status, AgentWorking)
    }
    assert len(events) == len(started) + len(ended)
    assert started.keys() == ended.keys()

    def path(call: AgentCall) -> tuple[str, ...]:
        return tuple(started[caller].agent for caller in call.callers if caller in started)

    assert sorted(
        (*path(call), call.agent, call.request.to_str().splitlines()[0], type(call.status).__name__)
        for call in ended.values()
    ) == sorted(
        (
            ("manager", "moon", "AgentAnswered"),
            ("manager", "curator", "moon", "AgentAnswered"),
            ("manager", "curator", "searcher", f"{SEARCH} {HOSTILE}", "AgentAnswered"),
            ("manager", "curator", "searcher", f"{SEARCH} Moon water", "AgentAnswered"),
            ("manager", "writer", escape(HOSTILE, quote=False), "AgentAnswered"),
            ("manager", "writer", "Failing topic", "AgentFailed"),
            ("manager", "chief_editor", DRAFT, "AgentAnswered"),
        )
    )
    assert all(
        f"<title>Found {escape(HOSTILE, quote=False)}</title>" in call.status.answer.to_str()
        for call in ended.values()
        if call.agent == "searcher" and isinstance(call.status, AgentAnswered)
    )


@pytest.mark.asyncio
async def test_calls_of_agents_tell_when_they_are_cancelled() -> None:
    team = Team()
    events: list[AgentCall] = []

    async def work() -> None:
        async with ctx.scope("test", *_state(team), isolated=True):
            ctx.spawn(_record, ctx.subscribe(AgentCall), events)
            async for _ in manager_agent.call(input="waiting"):
                pass

    task: Task[None] = create_task(work())
    await team.searchers_waiting()
    task.cancel()
    with pytest.raises(CancelledError):
        await task

    assert sorted(
        (call.agent, type(call.status).__name__)
        for call in events
        if not isinstance(call.status, AgentWorking)
    ) == [
        ("curator", "AgentStopped"),
        ("manager", "AgentStopped"),
        ("searcher", "AgentStopped"),
        ("searcher", "AgentStopped"),
    ]


# --- pages ---


def test_run_is_followed_from_the_form_to_the_press_review() -> None:
    with _client(Team()) as client:
        run: str = _start(client, HOSTILE)
        page: str = _ended(client, run)

        # the page after that does not listen to changes, there are none to come
        assert f"{run}/changes" not in page
        assert "<script>alert" not in page
        assert "7 agents · 3 searches · 1 draft · 1 article" in page
        assert "Failed" in page

        review: str = client.get(f"{run}?review=1").text
        assert "It has landed." in review
        assert "<script>alert" not in review
        assert "7 agents" in review
        assert _links(review) == ("https://news.example/1", ADDRESS)
        assert "javascript:alert(1)" in review  # only as a text
        assert f">{escape(HOSTILE)}</h2>" in review


def test_press_review_is_shown_whatever_its_length() -> None:
    with _client(Team()) as client:
        run: str = _start(client, "endless")
        _ended(client, run)
        assert ENDLESS.strip() in client.get(f"{run}?review=1").text


def _links(page: str) -> Sequence[str]:
    """Addresses of the links leading out of the page."""
    return tuple(unescape(href) for href in re.findall(r"<a\b[^>]*?href=\"?(http[^\"\s>]+)", page))


def test_what_changes_is_put_in_the_place_which_shows_it() -> None:
    with _client(Team()) as client:
        run: str = _start(client, "moon")
        page: str = _ended(client, run)
        call: str = re.findall(r"[?]call=([0-9a-f]{32})", page)[0]
        for query, parts, content in (
            ("", ("overview", "team"), "Curator"),
            (f"?call={call}", ("overview", "team", f"head-{call}", f"log-{call}"), ">You<"),
            ("?review=1", ("overview", "review"), "It has landed."),
        ):
            assert f"{run}/updates{query}" in unescape(client.get(f"{run}{query}").text)
            updates: str = client.get(f"{run}/updates{query}").text
            assert tuple(re.findall(r'<hx-partial hx-target="#([\w-]+)"', updates)) == parts
            assert all(re.search(rf"\bid=\"?{part}\b", updates) for part in parts)
            assert content in updates

        # what is picked on the page takes only its content
        part: str = client.get(
            f"{run}?call={call}", headers={"HX-Request": "true", "HX-Request-Type": "partial"}
        ).text
        assert part.startswith("<div")
        assert f"log-{call}" in part


def test_searchers_are_told_apart_by_what_they_search_for() -> None:
    team = Team()
    with _client(team) as client:
        run: str = _start(client, "waiting")
        assert client.portal is not None
        client.portal.call(team.searchers_waiting)
        assert client.get(run).text.count("Choosing what to search for") == 2

    with _client(Team()) as client:
        page: str = _ended(client, _start(client, "moon"))
        assert ">eVTOL · ice</div>" in page  # without the words which the topics share
        assert SEARCH not in page


@pytest.mark.parametrize(
    ("topics", "told"),
    (
        (("Electric aviation: new jets", "Electric aviation: rules"), ("new jets", "rules")),
        (("Moon — cleanup", "Moon — a probe - the rover"), ("cleanup", "a probe - the rover")),
        (("Search angle 1: jets", "Search angle 2: rules"), ("jets", "rules")),
        (("moon water", "Moon probes"), ("water", "probes")),
        (("Moon angle: water", "Moon angle: ice"), ("water", "ice")),
        *(
            (topics, topics)
            for topics in (
                ("GPT-5 pricing", "GPT-6 pricing"),
                ("GPT-5: pricing", "GPT-6: pricing"),
                ("Windows 10: support", "Windows 11: support"),
                ("$5 billion fund", "$6 billion fund"),
                (".NET 11", ".NET 12"),
                ("Moon Treaty", "Moon Rover"),
                ("Moon: water",),
                ("Moon: water", "Ice"),
            )
        ),
    ),
)
def test_topics_lose_only_what_all_of_them_start_with(
    topics: Sequence[str], told: Sequence[str]
) -> None:
    assert tuple(without_lead(dict(enumerate(topics)), subject="moon").values()) == tuple(told)


def test_draft_without_sources_is_not_counted() -> None:
    with _client(Team()) as client:
        page: str = _ended(client, _start(client, "sourceless"))
        assert "Writer" in page
        assert "draft" not in page.partition('id="team"')[0]


@pytest.mark.parametrize(
    ("seconds", "text"), ((0.4, "0 s"), (59.4, "59 s"), (59.6, "1 min 00 s"), (61, "1 min 01 s"))
)
def test_times_are_told_in_whole_seconds(seconds: float, text: str) -> None:
    started = datetime.now(UTC)
    assert passed(started, started + timedelta(seconds=seconds)) == text


# --- chats ---


def _chats(client: TestClient, run: str, agent: str, *, raw: bool = False) -> Sequence[str]:
    """Pages with the chats of all calls of the agent."""
    page: str = client.get(run).text
    return tuple(
        client.get(f"{run}?call={call}{'&raw=1' if raw else ''}").text
        for call in re.findall(rf"[?]call=([0-9a-f]{{32}})[^>]*>{agent}</button>", page)
    )


def _in_order(text: str, *parts: str) -> bool:
    position: int = 0
    for part in parts:
        position = text.find(part, position)
        if position < 0:
            return False

        position += len(part)

    return True


def test_chat_has_the_whole_exchange_in_order() -> None:
    with _client(Team()) as client:
        run: str = _start(client, "moon")
        _ended(client, run)
        (manager,) = _chats(client, run, "Manager")
        log: str = unescape(manager.partition('role="log"')[2])
        assert _in_order(
            log,
            "Instructions",
            "Manage press review",
            ">You<",
            "Prepare a press review",
            ">Curator<",
            ">Writer<",
            "Open the chat of Writer",
            "It has landed.",
            ">Writer<",
            "Failing topic",
            "Failed",
            ">Chief editor<",
            "It has landed.",  # given to the chief editor
            "It has landed.",  # and what came straight out of it
            ">Manager<",
            "It has landed.",
        )

        # the chats lead to each other
        for agent in ("Curator", "Writer", "Chief editor"):
            for chat in _chats(client, run, agent):
                assert "Called by Manager" in chat

        assert "Called by" not in manager
        for chat in _chats(client, run, "Searcher"):
            assert "Called by Curator" in chat
            # shown with the call though the model was not told of it
            assert _in_order(unescape(chat), ">search_news<", "Result", "Disguised", ">Searcher<")

        (_, failed) = _chats(client, run, "Writer")
        assert "It failed, the log of the server tells why." in failed


def test_chat_goes_on_while_the_agent_works() -> None:
    team = Team()
    with _client(team) as client:
        run: str = _start(client, "waiting")
        assert client.portal is not None
        client.portal.call(team.searchers_waiting)
        (curator,) = _chats(client, run, "Curator")
        log: str = curator.partition('role="log"')[2]
        assert log.count("Open the chat of Searcher") == 2
        assert log.count("aria-busy") == 3  # both calls and the curator

        client.post(f"{run}/stop")
        _ended(client, run)
        (curator,) = _chats(client, run, "Curator")
        log = curator.partition('role="log"')[2]
        assert "aria-busy" not in log
        assert log.count(">Stopped<") == 2
        assert "It was stopped before it answered." in log


def test_chat_follows_only_an_agent_which_works() -> None:
    team = Team()
    with _client(team) as client:
        run: str = _start(client, "waiting")
        assert client.portal is not None
        client.portal.call(team.searchers_waiting)
        assert all("data-chat-log" in chat for chat in _chats(client, run, "Curator"))

        client.post(f"{run}/stop")
        _ended(client, run)
        assert not any("data-chat-log" in chat for chat in _chats(client, run, "Curator"))


def test_chat_shows_calls_of_tools_which_do_not_exist() -> None:
    with _client(Team()) as client:
        run: str = _start(client, "odd")
        _ended(client, run)
        for raw in (False, True):
            chats: Sequence[str] = _chats(client, run, "Searcher", raw=raw)
            assert len(chats) == 2
            assert all("Unnamed tool" in chat for chat in chats)


def test_chat_shows_what_is_missing_as_nothing() -> None:
    request = ModelToolRequest.of(
        "write",
        tool="write_article",
        arguments={
            "topic": "Use <b>bold</b> words",
            "sources": [{"url": "https://news.example/1", "published_at": None}],
        },
    )
    asked = MultimodalContent.of(
        "<source><title>The &lt;u&gt;Moon&lt;/u&gt; &lt;live&gt;</title>"
        "<url>https://news.example/2</url></source>"
    )
    call = AgentCall(
        identifier=uuid4(),
        callers=(),
        requested=None,
        agent="manager",
        request=asked,
        started=datetime.now(UTC),
        status=AgentAnswered(ended=datetime.now(UTC), answer=MultimodalContent.empty),
    )
    run = Run(
        identifier=uuid4(),
        request=PressReviewRequest(subject="moon"),
        started=call.started,
        calls=(call,),
    ).with_exchange(
        AgentExchange(
            callers=(call.identifier,),
            instructions="",
            context=(ModelInput.of(asked), ModelOutput.of(request)),
        )
    )
    readable: str = _log(run, ShownChat(call=call))
    assert "None" not in readable
    assert "The Moon &lt;live&gt;" in readable
    assert "Use &lt;b&gt;bold&lt;/b&gt; words" in readable
    assert "&lt;u&gt;" in unescape(_log(run, ShownChat(call=call, raw=True)))


def _log(run: Run, shown: ShownChat) -> str:
    async def rendered() -> str:
        async with ctx.scope("test"):
            return render(exchange_log(run, shown))

    return asyncio.run(rendered())


def test_chat_leaves_nothing_out() -> None:
    with _client(Team()) as client:
        run: str = _start(client, "moon")
        _ended(client, run)
        for raw in (False, True):
            chat: str = unescape(_chats(client, run, "Writer", raw=raw)[0])
            assert PAGE in chat
            assert WRITER_INSTRUCTIONS in chat
            assert ("<fetched_sources>" in chat.partition("Fetched sources")[2]) == raw


def test_chats_escape_what_is_written_there() -> None:
    with _client(Team()) as client:
        run: str = _start(client, HOSTILE)
        _ended(client, run)
        chats: Sequence[str] = tuple(
            chat
            for agent in ("Manager", "Curator", "Searcher", "Writer", "Chief editor")
            for raw in (False, True)
            for chat in _chats(client, run, agent, raw=raw)
        )

    assert len(chats) == 14
    assert any("javascript:alert(1)" in chat for chat in chats)
    for chat in chats:
        assert "<script>alert" not in chat
        assert not re.search(r"""(?:href|src)=["']?\s*javascript:""", chat)
        assert SECRET not in chat


@pytest.mark.parametrize(
    "text",
    (
        "Just words with a < b and a > b",
        "Before <article><title>Moon</title><body>Landed</body>kept</article> after",
        "<article><title>Moon</title><body>never closed",
        "<topics><topic><description>Moon</description><sources><source>bare</source></sources>"
        "loose</topic></topics>",
        "<source><url>https://news.example/1</url><note>kept</note> loose</source>",
        '<content url="https://news.example/1">page with <article> of its own</content>',
        "<selected_articles></selected_articles><unknown a='1'>kept</unknown>",
    ),
)
def test_reading_keeps_all_words(text: str) -> None:
    read_words: str = _all_text(read(text))
    for word in re.findall(r"[\w:/.]+", re.sub(r"</?\w+[^<>]*>", " ", text)):
        assert word in read_words


def test_reading_keeps_tags_told_in_a_sentence() -> None:
    told: str = "Cite two sources from the group in <used_sources>."
    assert read(told) == (Plain(text=told),)
    # while those which hold something are not worth showing
    assert read("<topics>\n  <source><url>https://news.example/1</url></source>\n</topics>") == (
        Sources(sources=(Source(url="https://news.example/1"),)),
    )


@pytest.mark.parametrize(
    "repeated",
    (
        "<source>",
        "<topic><source><article>",
        "<sources>",
        "<source ",
        "</source>",
        "<source><url>",
        "<topic></topic>",
        "<a>x",
        "\n ",
        " ",
        "<",
        "&",
        "a",
    ),
)
def test_reading_takes_time_linear_to_the_length(repeated: str) -> None:
    text: str = repeated * (100_000 // len(repeated))
    started: float = time.perf_counter()
    read(text)
    read(f"<{text}")
    press_review_articles(
        MultimodalContent.of(f"<article><title>Moon</title><body>{text}.</body></article>")
    )
    # a fraction of it, while many seconds when each tag is looked for over and over
    assert time.perf_counter() - started < 3


def _all_text(blocks: Sequence[Block]) -> str:
    return " ".join(
        " ".join(
            (
                str(block),
                _all_text(read(block.rest)) if isinstance(block, Draft | Topic) else "",
            )
        )
        for block in blocks
    )


# --- runs ---


def test_stopping_a_run_cancels_its_agents() -> None:
    team = Team()
    with _client(team) as client:
        run: str = _start(client, "waiting")
        assert client.portal is not None
        client.portal.call(team.searchers_waiting)
        page: str = client.get(run).text
        assert f"{run}/changes" in page
        assert f"{run}/stop" in page

        assert client.post(f"{run}/stop").status_code == 204
        page = _ended(client, run)

    assert team.cancelled == 2
    assert "The press review was stopped." in page
    assert "Working" not in page
    assert f"{run}/stop" not in page


@pytest.mark.asyncio
async def test_following_a_run_ends_when_the_time_is_over() -> None:
    # the server waits for open streams before it stops the runs
    async with ctx.scope("test", *_state(Team()), disposables=(RunsMemory(),)):
        memory: RunsMemory = ctx.state(Runs).memory
        preparation: Preparation = memory.start(PressReviewRequest(subject="waiting"))
        followed: Sequence[Run] = [state async for state in preparation.follow(seconds=0)]

    assert followed
    assert all(state.working for state in followed)


def test_closing_the_application_cancels_its_runs() -> None:
    team = Team()
    with _client(team) as client:
        _start(client, "waiting")
        assert client.portal is not None
        client.portal.call(team.searchers_waiting)

    assert team.cancelled == 2


@pytest.mark.parametrize(
    ("subject", "message"),
    (
        ("empty", "No article was left"),
        ("broken", "Preparing the press review failed"),
    ),
)
def test_run_without_a_press_review_tells_so(subject: str, message: str) -> None:
    with _client(Team()) as client:
        page: str = _ended(client, _start(client, subject))

    assert message in page
    assert SECRET not in page


def test_only_two_runs_work_at_once() -> None:
    with _client(Team()) as client:
        run: str = _start(client, "waiting")
        _start(client, "waiting")
        refused = client.post("/runs", data={"subject": "third"})
        assert refused.status_code == 409
        assert "At most 2 press reviews are prepared at once" in refused.text
        assert "third" in refused.text  # what was written stays in the form

        client.post(f"{run}/stop")
        _ended(client, run)
        _ended(client, _start(client, "third"))


def test_only_the_latest_runs_are_kept_and_those_which_work() -> None:
    with _client(Team()) as client:
        working: str = _start(client, "waiting")
        ended: Sequence[str] = [_start_and_end(client) for _ in range(MAX_KEPT)]

        assert client.get(working).status_code == 200
        assert client.get(ended[0]).status_code == 404
        assert all(client.get(run).status_code == 200 for run in ended[1:])


def _start_and_end(client: TestClient) -> str:
    run: str = _start(client, "empty")
    _ended(client, run)
    return run


@pytest.mark.parametrize(
    "form",
    ({"subject": " "}, {"subject": "moon", "days_back": "0"}, {"subject": "m" * 501}),
    ids=("no subject", "no days", "long subject"),
)
def test_form_is_shown_again_when_it_is_wrong(form: Mapping[str, str]) -> None:
    with _client(Team()) as client:
        assert client.post("/runs", data=form).status_code == 422
        assert "/runs/" not in client.get("/").text


def test_other_sites_can_not_start_runs() -> None:
    with _client(Team()) as client:
        form: Mapping[str, str] = {"subject": "moon"}
        evil: str = "http://evil.example"
        assert client.post("/runs", data=form, headers={"Origin": evil}).status_code == 403
        assert client.post(f"{evil}/runs", data=form, headers={"Origin": evil}).status_code == 400
        assert "/runs/" not in client.get("/").text
