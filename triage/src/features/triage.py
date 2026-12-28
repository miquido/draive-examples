from collections.abc import Sequence
from typing import Final

from draive import (
    DecisionGeneration,
    DecisionOption,
    DecisionRatingAnswer,
    GenerationOutputMissing,
    Meta,
    ModelGeneration,
    ModelOutputInvalid,
    MultimodalContent,
    State,
    Step,
    StepRetriesExhausted,
    StepState,
    step,
)

from features.ticket import DetailsRequest, Escalation, Outcome, Reply, Ticket

__all__ = ("triage",)


async def triage(text: str, /) -> Outcome:
    """Decide what to do with the ticket and prepare it."""
    state: StepState = await _TRIAGE.process((), _Received(text=text))
    return state.get(_Triaged, required=True).outcome


class _Received(State):
    text: str


class _Triaged(State):
    outcome: Outcome


READ_INSTRUCTION: Final[str] = """\
You are reading tickets sent to the support of an online shop.
Extract the details of the ticket. Never guess what the ticket does not say.
"""

REPLY_INSTRUCTION: Final[str] = """\
You are answering tickets sent to the support of an online shop, use only these facts:
- Orders are delivered within 5 working days, tracking is available under "My orders".
- Unused products can be returned within 30 days, the return form is under "My orders".
- Passwords are changed with "Forgot password" on the sign in page.
"""

DETAILS_INSTRUCTION: Final[str] = """\
You are answering tickets sent to the support of an online shop.
Ask for what is missing to handle the ticket. Never ask for what is already known.
"""

_RESPOND_WITHIN_HOURS: Final[int] = 24  # unless the urgency tells otherwise

URGENCY_LEVELS: Final[Sequence[DecisionOption]] = (
    # meta comes back with the decided level, it is not sent to the model
    DecisionOption(
        identifier="low",
        description="A question or an inconvenience",
        meta=Meta.of({"respond_within_hours": 72}),
    ),
    DecisionOption(
        identifier="normal",
        description="Something the customer paid for does not work or is missing",
        meta=Meta.of({"respond_within_hours": _RESPOND_WITHIN_HOURS}),
    ),
    DecisionOption(
        identifier="critical",
        description="Losing money or access right now, or a safety risk",
        meta=Meta.of({"respond_within_hours": 1}),
    ),
)


@step
async def _read(state: StepState) -> StepState:
    return state.updating_artifacts(
        await ModelGeneration.generate(
            Ticket,
            instructions=READ_INSTRUCTION,
            input=state.get(_Received, required=True).text,
        )
    )


@step
async def _rate_urgency(state: StepState) -> StepState:
    return state.updating_artifacts(
        await DecisionGeneration.rate(
            input=state.get(_Received, required=True).text,
            criteria="How urgent is the ticket for the customer?",
            levels=URGENCY_LEVELS,
        )
    )


@step
async def _reply(state: StepState) -> StepState:
    reply: Reply = await ModelGeneration.generate(
        Reply,
        instructions=REPLY_INSTRUCTION,
        input=state.get(_Received, required=True).text,
    )
    return state.updating_artifacts(_Triaged(outcome=reply))


@step
async def _request_details(state: StepState) -> StepState:
    request: DetailsRequest = await ModelGeneration.generate(
        DetailsRequest,
        instructions=DETAILS_INSTRUCTION,
        input=await _findings(state),
    )
    return state.updating_artifacts(_Triaged(outcome=request))


@step
async def _escalate(state: StepState) -> StepState:
    # all of it is already known, there is nothing to ask a model for
    urgency: DecisionRatingAnswer = state.get(DecisionRatingAnswer, required=True)
    escalation: Escalation = Escalation(
        reason=state.get(Ticket, required=True).summary,
        respond_within_hours=urgency.meta.get_int(
            "respond_within_hours", default=_RESPOND_WITHIN_HOURS
        ),
    )
    return state.updating_artifacts(_Triaged(outcome=escalation))


async def _findings(state: StepState) -> MultimodalContent:
    urgency: DecisionRatingAnswer = state.get(DecisionRatingAnswer, required=True)
    return MultimodalContent.of(
        f"<TICKET>\n{state.get(_Received, required=True).text}\n</TICKET>\n",
        f"<DETAILS>\n{state.get(Ticket, required=True).to_json()}\n</DETAILS>\n",
        f"<URGENCY>{urgency.level.identifier}</URGENCY>",
    )


def _invalid_answer(exc: Exception) -> bool:
    # Decoding fails with ValueError also when the answer breaks constraints of its type, a decision
    # out of the options is missing and a refusal is invalid. Anything else, as reaching a limit
    # of the provider, is not about the answer and is passed on.
    return isinstance(exc, ValueError | GenerationOutputMissing | ModelOutputInvalid)


_TRIAGE: Final[Step] = Step.sequence(
    # each step repeats only its own work
    _read.with_retry(limit=1, catching=_invalid_answer),
    _rate_urgency.with_retry(limit=1, catching=_invalid_answer),
    # the model chooses the path by names and descriptions of the steps
    Step.route(
        "What has to be done with the ticket?",
        _escalate.with_meta(
            name="escalate",
            description="A person is needed: critical urgency, a refund, a complaint or a threat",
        ),
        _request_details.with_retry(limit=1, catching=_invalid_answer).with_meta(
            name="request_details",
            description="It is about a specific order, but the order number is missing",
        ),
        _reply.with_retry(limit=1, catching=_invalid_answer).with_meta(
            name="reply",
            description="A question about delivery, tracking, returns or signing in",
        ),
        input=_findings,
    )
    .with_retry(limit=1, catching=_invalid_answer)
    # answers are still invalid - a person takes the ticket, with all that is known by now
    .with_fallback(_escalate, catching=StepRetriesExhausted),
).with_fallback(
    # not even the ticket or its urgency is known, still it is not lost
    Step.updating_artifacts(
        _Triaged(
            outcome=Escalation(
                reason="The ticket could not be processed automatically",
                respond_within_hours=_RESPOND_WITHIN_HOURS,
            )
        )
    ),
    catching=StepRetriesExhausted,
)
