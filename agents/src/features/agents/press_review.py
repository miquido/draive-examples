from collections.abc import MutableSequence, Sequence
from datetime import UTC, datetime
from typing import Annotated, Final

from draive import (
    MultimodalContent,
    MultimodalContentPart,
    ProcessingEvent,
    State,
    Verifier,
    ctx,
)

from features.agents.manager import manager_agent
from features.agents.render import PressReviewArticle, press_review_articles

__all__ = (
    "ARTICLES_TARGET",
    "COUNTRY",
    "DAYS_BACK",
    "LANGUAGE",
    "MAX_ARTICLES_TARGET",
    "MAX_DAYS_BACK",
    "MAX_SUBJECT_LENGTH",
    "PressReviewRequest",
    "prepare_press_review",
)

# used when not asked for otherwise
DAYS_BACK: Final[int] = 30
ARTICLES_TARGET: Final[int] = 5
LANGUAGE: Final[str] = "en-US"
COUNTRY: Final[str] = "global"

MAX_SUBJECT_LENGTH: Final[int] = 500
MAX_DAYS_BACK: Final[int] = 365
MAX_ARTICLES_TARGET: Final[int] = 20


def _verify_subject(value: str) -> str:
    if not value.strip() or len(value) > MAX_SUBJECT_LENGTH:
        raise ValueError(f"Subject must have from 1 to {MAX_SUBJECT_LENGTH} characters")

    return value


def _positive(name: str, *, limit: int) -> Verifier[int]:
    def verify(value: int) -> int:
        if not 1 <= value <= limit:
            raise ValueError(f"{name} must be from 1 to {limit}")

        return value

    return Verifier(verify)


class PressReviewRequest(State):
    subject: Annotated[str, Verifier(_verify_subject)]
    days_back: Annotated[int, _positive("Days back", limit=MAX_DAYS_BACK)] = DAYS_BACK
    articles_target: Annotated[int, _positive("Articles target", limit=MAX_ARTICLES_TARGET)] = (
        ARTICLES_TARGET
    )
    language: str = LANGUAGE
    country: str = COUNTRY


async def prepare_press_review(request: PressReviewRequest) -> Sequence[PressReviewArticle]:
    """Articles of the press review, there may be none left.

    The agents use the model, the web and Tavily of the current scope.
    """
    parts: MutableSequence[MultimodalContentPart] = []
    async with ctx.closing(manager_agent.call(input=_message(request))) as chunks:
        async for chunk in chunks:
            if isinstance(chunk, ProcessingEvent):
                ctx.log_info(f"Agents event: {chunk.event}")

            else:
                parts.append(chunk)

    return press_review_articles(MultimodalContent.of(*parts))


def _message(request: PressReviewRequest) -> str:
    return f"""\
Prepare a press review on the following topic:
{request.subject}

Constraints:

- Current date: {datetime.now(UTC).date().isoformat()}
- Focus on recent coverage from the last {request.days_back} days.
- Preferred language locale: {request.language}.
- Preferred regional focus: {request.country}.
- Articles target: {request.articles_target} distinct article blocks.
- Prefer sources matching the locale and region unless clearly relevant context requires otherwise.\
"""
