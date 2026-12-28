import argparse
from asyncio import run
from collections.abc import MutableSequence
from datetime import UTC, datetime

from draive import (
    MultimodalContent,
    MultimodalContentPart,
    ProcessingEvent,
    State,
    ctx,
    getenv_bool,
    getenv_str,
    setup_logging,
)
from draive.gemini import Gemini, GeminiConfig
from draive.httpx import HTTPXClient
from draive.openai import OpenAI, OpenAIResponsesConfig

from features.agents import manager_agent, render_press_review
from integrations.tavily import TavilyConfig, tavily


async def prepare(
    request: str,
    *,
    provider: OpenAI | Gemini,
    model: State,
) -> None:
    # everything the agents use is put together here - they find it in the scope
    async with ctx.scope(
        "preparation",
        model,
        tavily(),
        TavilyConfig(),
        disposables=(
            provider,
            HTTPXClient(),
        ),
    ):
        parts: MutableSequence[MultimodalContentPart] = []
        async for chunk in manager_agent.call(input=request):
            if isinstance(chunk, ProcessingEvent):
                ctx.log_info(f"Agents event: {chunk.event}")

            else:
                parts.append(chunk)

        print(render_press_review(MultimodalContent.of(*parts)))


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare press review")
    parser.add_argument(
        "--subject",
        required=True,
        help="Subject for press review",
    )
    parser.add_argument(
        "--days-back",
        type=int,
        default=30,
        help="How many recent days of coverage to prioritize",
    )
    parser.add_argument(
        "--language",
        default="en-US",
        help="Preferred source language locale, for example en-US",
    )
    parser.add_argument(
        "--country",
        default="global",
        help="Preferred regional focus",
    )
    parser.add_argument(
        "--articles-target",
        type=int,
        default=5,
        help="Target number of distinct final article blocks",
    )
    parser.add_argument(
        "--model",
        # prompts are tuned to a model - GPT-6 ones follow the review rules of the chief editor so
        # strictly that no article is left
        default=getenv_str("PRESS_REVIEW_MODEL", default="gpt-5.4-mini"),
        help="Model used by the agents, defaults to PRESS_REVIEW_MODEL or gpt-5.4-mini",
    )
    parser.add_argument(
        "--provider",
        default=getenv_str("PRESS_REVIEW_MODEL_PROVIDER", default="openai"),
        help="'openai' or 'gemini', defaults to PRESS_REVIEW_MODEL_PROVIDER or openai",
    )
    args = parser.parse_args()

    if args.days_back < 1:
        parser.error("--days-back must be at least 1")

    if args.articles_target < 1:
        parser.error("--articles-target must be at least 1")

    provider: OpenAI | Gemini
    model: State
    match args.provider.lower():
        case "openai":
            provider, model = OpenAI(), OpenAIResponsesConfig(model=args.model)

        case "gemini":
            provider, model = Gemini(), GeminiConfig(model=args.model)

        case _:
            parser.error("--provider must be 'openai' or 'gemini'")

    # given explicitly, the default is read before `.env` is loaded
    setup_logging("agents", debug=getenv_bool("DEBUG_LOGGING", default=__debug__))
    run(
        prepare(
            f"""\
Prepare a press review on the following topic:
{args.subject}

Constraints:

- Current date: {datetime.now(UTC).date().isoformat()}
- Focus on recent coverage from the last {args.days_back} days.
- Preferred language locale: {args.language}.
- Preferred regional focus: {args.country}.
- Articles target: {args.articles_target} distinct article blocks.
- Prefer sources matching the locale and region unless clearly relevant context requires otherwise.\
""",
            provider=provider,
            model=model,
        )
    )


main()
