import argparse
from asyncio import run

from draive import State, ctx, getenv_bool, setup_logging
from draive.gemini import Gemini
from draive.httpx import HTTPXClient
from draive.openai import OpenAI

from features.agents import (
    ARTICLES_TARGET,
    COUNTRY,
    DAYS_BACK,
    LANGUAGE,
    PressReviewRequest,
    prepare_press_review,
)
from integrations.providers import default_model, default_provider, model_provider
from integrations.tavily import TavilyConfig, tavily


async def prepare(
    request: PressReviewRequest,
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
        print(await prepare_press_review(request))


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
        default=DAYS_BACK,
        help="How many recent days of coverage to prioritize",
    )
    parser.add_argument(
        "--language",
        default=LANGUAGE,
        help="Preferred source language locale, for example en-US",
    )
    parser.add_argument(
        "--country",
        default=COUNTRY,
        help="Preferred regional focus",
    )
    parser.add_argument(
        "--articles-target",
        type=int,
        default=ARTICLES_TARGET,
        help="Target number of distinct final article blocks",
    )
    parser.add_argument(
        "--model",
        default=default_model(),
        help="Model used by the agents, defaults to PRESS_REVIEW_MODEL or gpt-5.4-mini",
    )
    parser.add_argument(
        "--provider",
        default=default_provider(),
        help="'openai' or 'gemini', defaults to PRESS_REVIEW_MODEL_PROVIDER or openai",
    )
    args = parser.parse_args()

    if args.days_back < 1:
        parser.error("--days-back must be at least 1")

    if args.articles_target < 1:
        parser.error("--articles-target must be at least 1")

    try:
        provider, model = model_provider(args.provider, model=args.model)

    except ValueError:
        parser.error("--provider must be 'openai' or 'gemini'")

    # given explicitly, the default is read before `.env` is loaded
    setup_logging("agents", debug=getenv_bool("DEBUG_LOGGING", default=__debug__))
    run(
        prepare(
            PressReviewRequest(
                subject=args.subject,
                days_back=args.days_back,
                articles_target=args.articles_target,
                language=args.language,
                country=args.country,
            ),
            provider=provider,
            model=model,
        )
    )


main()
