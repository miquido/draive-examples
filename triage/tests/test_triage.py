"""The whole flow runs here - only the model is replaced, with answers given one after another."""

import json
from collections.abc import AsyncGenerator, Mapping, MutableSequence, Sequence
from typing import Any

import pytest
from draive import (
    DecisionModel,
    GenerativeModel,
    ModelRateLimit,
    TextContent,
    ctx,
    generate_completion_decisions,
)

from features.ticket import DetailsRequest, Escalation, Outcome, Reply
from features.triage import triage

TICKET = {"category": "order", "summary": "The package is late", "order": "ORD-123456"}
URGENCY = {"reasoning": "", "level": "normal"}


async def _triage(*answers: Mapping[str, Any] | Exception) -> tuple[Outcome, Sequence[str]]:
    """Outcome of the ticket and what the model was asked about, using all of the answers."""
    asked: MutableSequence[str] = []

    async def generating(*, context: Any, **_: Any) -> AsyncGenerator[Any]:
        asked.append(str(context[-1]))
        answer: Mapping[str, Any] | Exception = answers[len(asked) - 1]
        if isinstance(answer, Exception):
            raise answer

        yield TextContent.of(json.dumps(answer))

    async with ctx.scope(
        "test",
        GenerativeModel(generating=generating),
        DecisionModel(generating=generate_completion_decisions),
    ):
        outcome: Outcome = await triage("Where is my package?")

    assert len(asked) == len(answers)
    return outcome, asked


def _route(name: str) -> Mapping[str, Any]:
    return {"reasoning": "", "choice": name}


@pytest.mark.asyncio
async def test_simple_ticket_is_replied() -> None:
    outcome, asked = await _triage(TICKET, URGENCY, _route("reply"), {"message": "Soon"})

    assert outcome == Reply(message="Soon")
    # the path is chosen knowing what was found before
    assert "ORD-123456" in asked[2]
    assert "<URGENCY>normal</URGENCY>" in asked[2]


@pytest.mark.asyncio
async def test_incomplete_ticket_is_asked_about() -> None:
    outcome, _ = await _triage(
        {**TICKET, "order": None},
        URGENCY,
        _route("request_details"),
        {"questions": ["What is the order number?"]},
    )

    assert outcome == DetailsRequest(questions=("What is the order number?",))


@pytest.mark.asyncio
async def test_urgent_ticket_is_escalated_in_its_time() -> None:
    outcome, _ = await _triage(TICKET, {**URGENCY, "level": "critical"}, _route("escalate"))

    assert outcome == Escalation(reason="The package is late", respond_within_hours=1)


@pytest.mark.parametrize(
    "invalid",
    (
        {**TICKET, "category": "weather"},
        {**TICKET, "summary": "late " * 100},
        {**TICKET, "order": "123456"},
        {"category": "order"},
    ),
)
@pytest.mark.asyncio
async def test_invalid_answer_is_asked_for_again(invalid: Mapping[str, Any]) -> None:
    outcome, _ = await _triage(invalid, TICKET, URGENCY, _route("reply"), {"message": "Soon"})

    assert outcome == Reply(message="Soon")


@pytest.mark.asyncio
async def test_ticket_which_can_not_be_read_goes_to_a_person() -> None:
    outcome, _ = await _triage({}, {})

    assert isinstance(outcome, Escalation)
    assert "automatically" in outcome.reason


@pytest.mark.parametrize(
    "invalid",
    (
        (_route("ignore"), _route("ignore")),
        (_route("request_details"), {"questions": []}, {"questions": ["?"] * 4}),
    ),
)
@pytest.mark.asyncio
async def test_ticket_without_a_valid_path_is_escalated_in_its_time(
    invalid: Sequence[Mapping[str, Any]],
) -> None:
    outcome, _ = await _triage(TICKET, {**URGENCY, "level": "critical"}, *invalid)

    assert outcome == Escalation(reason="The package is late", respond_within_hours=1)


@pytest.mark.asyncio
async def test_invalid_answer_does_not_change_the_path() -> None:
    outcome, _ = await _triage(
        TICKET,
        URGENCY,
        _route("ignore"),
        _route("request_details"),
        {"questions": []},
        {"questions": ["Which one?"]},
    )

    assert outcome == DetailsRequest(questions=("Which one?",))


@pytest.mark.asyncio
async def test_provider_failure_is_not_an_invalid_answer() -> None:
    with pytest.raises(ModelRateLimit):
        await _triage(ModelRateLimit(provider="test", model="test", retry_after=1))
