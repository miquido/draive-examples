from collections.abc import MutableSequence
from datetime import UTC, datetime
from typing import Final

from draive import MultimodalContent, MultimodalContentPart, ProcessingEvent, State, ctx

from features.agents.manager import manager_agent
from features.agents.render import render_press_review

__all__ = (
    "ARTICLES_TARGET",
    "COUNTRY",
    "DAYS_BACK",
    "LANGUAGE",
    "PressReviewRequest",
    "prepare_press_review",
)

# used when not asked for otherwise
DAYS_BACK: Final[int] = 30
ARTICLES_TARGET: Final[int] = 5
LANGUAGE: Final[str] = "en-US"
COUNTRY: Final[str] = "global"


class PressReviewRequest(State):
    subject: str
    days_back: int = DAYS_BACK
    articles_target: int = ARTICLES_TARGET
    language: str = LANGUAGE
    country: str = COUNTRY


async def prepare_press_review(request: PressReviewRequest) -> str:
    """Markdown of the press review, empty when no article was left.

    The agents use the model, the web and Tavily of the current scope.
    """
    parts: MutableSequence[MultimodalContentPart] = []
    async with ctx.closing(manager_agent.call(input=_message(request))) as chunks:
        async for chunk in chunks:
            if isinstance(chunk, ProcessingEvent):
                ctx.log_info(f"Agents event: {chunk.event}")

            else:
                parts.append(chunk)

    return render_press_review(MultimodalContent.of(*parts))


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
