import re
from collections.abc import Sequence
from typing import Annotated, Final, Literal

from draive import Description, Specification, State, Verifier

__all__ = (
    "DetailsRequest",
    "Escalation",
    "Outcome",
    "Reply",
    "Ticket",
)

_ORDER: Final[str] = "^ORD-[0-9]{6}$"
_MAX_SUMMARY_LENGTH: Final[int] = 120
_MAX_QUESTIONS: Final[int] = 3


def _verify_summary(value: str) -> str:
    if len(value) > _MAX_SUMMARY_LENGTH:
        raise ValueError(f"Summary is longer than {_MAX_SUMMARY_LENGTH} characters")

    return value


def _verify_order(value: str | None) -> str | None:
    if value is not None and not re.fullmatch(_ORDER, value):
        raise ValueError(f"Order number does not match {_ORDER}")

    return value


def _verify_questions(value: Sequence[str]) -> Sequence[str]:
    if not 1 <= len(value) <= _MAX_QUESTIONS:
        raise ValueError(f"There has to be from 1 to {_MAX_QUESTIONS} questions")

    return value


# The model gets types, descriptions and specifications as the schema of its answer.
# Verifiers stay here and reject an answer breaking their rules - describe those rules as well.
class Ticket(State, serializable=True):
    """What the ticket is about, read from its text."""

    category: Annotated[
        Literal["order", "payment", "account", "other"],
        Description("Subject of the ticket, `other` when none of the rest fits"),
    ]
    summary: Annotated[
        str,
        Description(f"The problem in one sentence of at most {_MAX_SUMMARY_LENGTH} characters"),
        Verifier(_verify_summary),
    ]
    # providers may demand a value for each field - None lets the model tell that there is none
    order: Annotated[
        str | None,
        Description("Order number exactly as in the ticket, null when it is not there"),
        Specification({"anyOf": [{"type": "string", "pattern": _ORDER}, {"type": "null"}]}),
        Verifier(_verify_order),
    ] = None


class Reply(State, serializable=True):
    """The ticket can be answered right away."""

    message: Annotated[
        str,
        Description("Complete reply to the customer, polite and at most five sentences long"),
    ]


class DetailsRequest(State, serializable=True):
    """The ticket can't be handled until the customer tells more."""

    questions: Annotated[
        Sequence[str],
        Description(f"From 1 to {_MAX_QUESTIONS} questions, each about a single missing detail"),
        Verifier(_verify_questions),
    ]


class Escalation(State, serializable=True):
    """The ticket needs a person."""

    reason: str
    respond_within_hours: int


type Outcome = Reply | DetailsRequest | Escalation
