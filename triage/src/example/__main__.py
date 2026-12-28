import argparse
from asyncio import run
from typing import Final

from draive import DecisionModel, ctx, generate_completion_decisions, getenv_bool, setup_logging
from draive.openai import OpenAI, OpenAIResponsesConfig

from features.ticket import DetailsRequest, Escalation, Outcome, Reply
from features.triage import triage

SAMPLE: Final[str] = "Hi, my package was supposed to be here a week ago. Where is it? Anna"


async def process(ticket: str) -> None:
    async with ctx.scope(
        "triage",
        OpenAIResponsesConfig(model="gpt-6.1-terra"),
        # OpenAI provides no model made for decisions, let the generative one make them
        DecisionModel(generating=generate_completion_decisions),
        disposables=(OpenAI(),),
    ):
        outcome: Outcome = await triage(ticket)

    print("----------------------[TRIAGE]----------------------")
    match outcome:
        case Reply():
            print(f"Reply to the customer:\n{outcome.message}")

        case DetailsRequest():
            print("Ask the customer:", *outcome.questions, sep="\n- ")

        case Escalation():
            print(f"Escalate, respond within {outcome.respond_within_hours} h:")
            print(outcome.reason)

    print("----------------------------------------------------")


def main() -> None:
    parser = argparse.ArgumentParser(description="Triage a support ticket")
    parser.add_argument(
        "ticket",
        nargs="?",
        default=SAMPLE,
        help="Text of the ticket, a sample one is used without it",
    )
    args = parser.parse_args()

    # logs have each operation and metric, without them only warnings are printed
    if getenv_bool("DEBUG_LOGGING", default=False):
        setup_logging("triage", debug=True)

    run(process(args.ticket))


main()
