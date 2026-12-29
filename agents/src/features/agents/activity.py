from asyncio import CancelledError
from collections.abc import AsyncGenerator, MutableSequence, Sequence
from datetime import UTC, datetime
from uuid import UUID

from draive import (
    Agent,
    AgentMessage,
    AgentThread,
    MultimodalContent,
    MultimodalContentPart,
    ProcessingEvent,
    State,
    ctx,
)

__all__ = (
    "AgentAnswered",
    "AgentCall",
    "AgentFailed",
    "AgentStopped",
    "AgentWorking",
    "observed",
)


class AgentWorking(State):
    pass


class AgentAnswered(State):
    ended: datetime
    answer: MultimodalContent


class AgentFailed(State):
    ended: datetime


class AgentStopped(State):
    """Cancelled, or left by its caller before it was done."""

    ended: datetime


class AgentCall(State):
    """A single call of an agent, an event sent when it starts and once more when it ends."""

    identifier: UUID
    callers: Sequence[UUID]  # calls it was made within, outermost first
    agent: str
    request: MultimodalContent
    started: datetime
    status: AgentWorking | AgentAnswered | AgentFailed | AgentStopped


def observed(agent: Agent) -> Agent:
    """The same agent, telling about each of its calls with `AgentCall` events of the context.

    Whoever wants to know subscribes with `ctx.subscribe(AgentCall)` in a scope around the call,
    without a subscriber nothing happens. Meant for agents without a memory - only calls are passed
    on to the agent, not messages sent aside of them.
    """

    async def executing(
        message: AgentMessage,
    ) -> AsyncGenerator[MultimodalContentPart | ProcessingEvent]:
        # draive knows which call runs within which one, also when many run at the same time
        thread: AgentThread = ctx.state(AgentThread)
        call = AgentCall(
            identifier=thread.execution,
            callers=thread.enclosing,
            agent=agent.identity.name,
            request=message.content,
            started=datetime.now(UTC),
            status=AgentWorking(),
        )
        ctx.send(call)
        answer: MutableSequence[MultimodalContentPart] = []
        try:
            async with ctx.closing(agent.respond(message)) as chunks:
                async for chunk in chunks:
                    if not isinstance(chunk, ProcessingEvent):
                        answer.append(chunk)

                    yield chunk

        except Exception:
            ctx.send(call.updating(status=AgentFailed(ended=datetime.now(UTC))))
            raise

        except CancelledError, GeneratorExit:
            ctx.send(call.updating(status=AgentStopped(ended=datetime.now(UTC))))
            raise

        ctx.send(
            call.updating(
                status=AgentAnswered(
                    ended=datetime.now(UTC),
                    answer=MultimodalContent.of(*answer),
                )
            )
        )

    # the identity is what a tool made of the agent is named and described after
    return Agent(identity=agent.identity, executing=executing)
