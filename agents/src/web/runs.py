from asyncio import Event, Task, create_task, gather, get_running_loop, timeout_at
from collections.abc import AsyncGenerator, Mapping, Sequence
from datetime import UTC, datetime
from types import TracebackType
from typing import Final, final
from uuid import UUID, uuid4

from draive import GenerativeModel, Map, State, ctx

from features.agents import (
    AgentCall,
    AgentExchange,
    PressReviewRequest,
    observed_model,
    prepare_press_review,
)

__all__ = (
    "Run",
    "RunFailed",
    "RunFinished",
    "RunStopped",
    "RunWithoutArticles",
    "RunWorking",
    "Runs",
    "RunsMemory",
    "TooManyRuns",
)

MAX_WORKING: Final[int] = 2  # each of them costs money
MAX_KEPT: Final[int] = 10


class RunWorking(State):
    pass


class RunFinished(State):
    review: str  # markdown


class RunWithoutArticles(State):
    pass


class RunFailed(State):
    pass


class RunStopped(State):
    pass


class Run(State):
    """A press review with all calls of agents made for it so far, in the order they started."""

    identifier: UUID
    request: PressReviewRequest
    started: datetime
    calls: Sequence[AgentCall] = ()
    exchanges: Mapping[UUID, AgentExchange] = Map()  # the last one of each execution
    status: RunWorking | RunFinished | RunWithoutArticles | RunFailed | RunStopped = RunWorking()

    @property
    def working(self) -> bool:
        return isinstance(self.status, RunWorking)

    def call(self, identifiers: Sequence[UUID], /) -> AgentCall | None:
        """The innermost of nested calls which is known, those not observed are left out."""
        known: Mapping[UUID, AgentCall] = {call.identifier: call for call in self.calls}
        return next((known[key] for key in reversed(identifiers) if key in known), None)

    def exchange(self, call: AgentCall, /) -> AgentExchange | None:
        """What the agent of the call and the model told each other, None before they did."""
        for exchange in self.exchanges.values():
            asking: AgentCall | None = self.call(exchange.callers)
            if asking is not None and asking.identifier == call.identifier:
                return exchange

        return None

    def with_exchange(self, exchange: AgentExchange, /) -> Run:
        return self.updating(exchanges=Map({**self.exchanges, exchange.callers[-1]: exchange}))

    def with_call(self, call: AgentCall, /) -> Run:
        """The run with a new call, or with one it already has as it is now."""
        if any(known.identifier == call.identifier for known in self.calls):
            return self.updating(
                calls=tuple(
                    call if known.identifier == call.identifier else known for known in self.calls
                )
            )

        return self.updating(calls=(*self.calls, call))


class TooManyRuns(Exception):
    pass


@final
class _Preparation:
    """A run with the task working on it, the only one changing it."""

    def __init__(self, request: PressReviewRequest) -> None:
        self.run: Run = Run(identifier=uuid4(), request=request, started=datetime.now(UTC))
        self.changed: Event = Event()  # each change sets it and puts a new one in its place
        # not `ctx.spawn`, the scope of the request which starts the run would wait for its end
        self.task: Task[None] = create_task(self._prepare())

    async def _prepare(self) -> None:
        status: RunFinished | RunWithoutArticles | RunFailed | RunStopped = RunStopped()
        try:
            # isolated, so when the run is stopped only the agents are cancelled - recording takes
            # what they tell at last and ends on its own
            async with ctx.scope(
                "press_review",
                observed_model(ctx.state(GenerativeModel)),
                isolated=True,
            ):
                ctx.spawn(self._record_calls, ctx.subscribe(AgentCall))
                ctx.spawn(self._record_exchanges, ctx.subscribe(AgentExchange))
                try:
                    review: str = await prepare_press_review(self.run.request)
                    status = RunFinished(review=review) if review else RunWithoutArticles()

                except Exception as exc:
                    ctx.log_error("Preparing press review failed", exception=exc)
                    status = RunFailed()

        finally:
            self._change(self.run.updating(status=status))

    async def _record_calls(self, calls: AsyncGenerator[AgentCall]) -> None:
        async for call in calls:
            self._change(self.run.with_call(call))

    async def _record_exchanges(self, exchanges: AsyncGenerator[AgentExchange]) -> None:
        async for exchange in exchanges:
            self._change(self.run.with_exchange(exchange))

    def _change(self, run: Run) -> None:
        self.run = run
        self.changed.set()
        self.changed = Event()


@final
class RunsMemory:
    """Runs of the application, stopped together with it. Only the latest ones are kept."""

    def __init__(self) -> None:
        self._preparations: dict[UUID, _Preparation] = {}

    def latest(self) -> Sequence[Run]:
        return tuple(preparation.run for preparation in reversed(self._preparations.values()))

    def run(self, identifier: UUID, /) -> Run | None:
        preparation: _Preparation | None = self._preparations.get(identifier)
        return preparation.run if preparation is not None else None

    def start(self, request: PressReviewRequest, /) -> Run:
        ended: Sequence[UUID] = tuple(
            identifier
            for identifier, preparation in self._preparations.items()
            if not preparation.run.working
        )
        if len(self._preparations) - len(ended) >= MAX_WORKING:
            raise TooManyRuns

        if len(self._preparations) >= MAX_KEPT:
            del self._preparations[ended[0]]

        preparation = _Preparation(request)
        self._preparations[preparation.run.identifier] = preparation
        return preparation.run

    def stop(self, identifier: UUID, /) -> None:
        """Cancel the run with all of its agents, nothing happens to one which has ended."""
        preparation: _Preparation | None = self._preparations.get(identifier)
        if preparation is not None and not preparation.task.cancelling():
            preparation.task.cancel()

    async def follow(self, identifier: UUID, /, *, seconds: float) -> AsyncGenerator[Run]:
        """The run as it is and again after it changes, until it ends or the time is over."""
        deadline: float = get_running_loop().time() + seconds
        preparation: _Preparation | None = self._preparations.get(identifier)
        while preparation is not None:
            changed: Event = preparation.changed
            run: Run = preparation.run
            yield run
            if not run.working:
                break

            try:
                async with timeout_at(deadline):
                    await changed.wait()

            except TimeoutError:
                break

    async def __aenter__(self) -> Runs:
        return Runs(memory=self)

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        for identifier in self._preparations:
            self.stop(identifier)

        await gather(
            *(preparation.task for preparation in self._preparations.values()),
            return_exceptions=True,
        )


class Runs(State):
    """Gives the runs to requests, with `ctx.state(Runs).memory`."""

    memory: RunsMemory
