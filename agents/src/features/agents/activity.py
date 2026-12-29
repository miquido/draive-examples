from asyncio import CancelledError
from collections.abc import AsyncGenerator, MutableSequence, Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from draive import (
    Agent,
    AgentMessage,
    AgentThread,
    GenerativeModel,
    ModelContext,
    ModelInstructions,
    ModelOutput,
    ModelOutputChunk,
    ModelToolRequest,
    MultimodalContent,
    MultimodalContentPart,
    ProcessingEvent,
    State,
    ctx,
)
from draive.models import model_output_blocks

__all__ = (
    "AgentAnswered",
    "AgentCall",
    "AgentExchange",
    "AgentFailed",
    "AgentStopped",
    "AgentWorking",
    "observed",
    "observed_model",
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
    requested: str | None  # identifier of the tool request it was made for, if any
    agent: str
    request: MultimodalContent
    started: datetime
    status: AgentWorking | AgentAnswered | AgentFailed | AgentStopped


class AgentExchange(State):
    """What an agent and the model told each other, an event sent when the model is asked and when
    it has answered. Each has all of it since the call started, taking the place of the former."""

    callers: Sequence[UUID]  # calls the model was asked within, outermost first
    instructions: str
    context: ModelContext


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
            # the scope of a tool has the request it runs for
            requested=ctx.state(ModelToolRequest).identifier
            if ctx.contains_state(ModelToolRequest)
            else None,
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


def observed_model(model: GenerativeModel) -> GenerativeModel:
    """The same model, telling what agents ask it and what it answers with `AgentExchange` events.

    Put it in a scope in place of the model, agents used there do not need to know.
    """

    async def generating(
        *,
        instructions: ModelInstructions,
        context: ModelContext,
        **extra: Any,
    ) -> AsyncGenerator[ModelOutputChunk]:
        thread: AgentThread = ctx.state(AgentThread)
        exchange = AgentExchange(
            callers=(*thread.enclosing, thread.execution),
            instructions=instructions,
            context=context,
        )
        ctx.send(exchange)
        answer: MutableSequence[ModelOutputChunk] = []
        async with ctx.closing(
            model.completion(instructions=instructions, context=context, **extra)
        ) as chunks:
            async for chunk in chunks:
                answer.append(chunk)
                yield chunk

        ctx.send(
            exchange.updating(context=(*context, ModelOutput.of(*model_output_blocks(answer))))
        )

    return GenerativeModel(generating=generating)
