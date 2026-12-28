import argparse
from asyncio import run

from draive import MultimodalContent, Step, ctx, getenv_bool, setup_logging
from draive.gemini import Gemini, GeminiConfig

from features.analysis import analysis
from features.transcription import transcription
from integrations.pdf import read_pdf


async def process(
    subject: str,
    *,
    pdf_path: str,
) -> None:
    async with ctx.scope(
        "processing",
        GeminiConfig(model="gemini-3.8-flash"),
        disposables=(Gemini(),),
    ):
        result: MultimodalContent = await Step.sequence(
            transcription(read_pdf(pdf_path)),
            analysis(subject),
        ).run()

        print("----------------------[ANSWER]----------------------")
        print(result.to_str())
        print("----------------------------------------------------")


def main() -> None:
    parser = argparse.ArgumentParser(description="Process PDF document with analysis")
    parser.add_argument(
        "--subject",
        required=True,
        help="Subject for analysis",
    )
    parser.add_argument(
        "--pdf-path",
        required=True,
        help="Path to the PDF file to process",
    )
    args = parser.parse_args()

    # given explicitly, the default is read before `.env` is loaded
    setup_logging("processing", debug=getenv_bool("DEBUG_LOGGING", default=__debug__))
    run(process(args.subject, pdf_path=args.pdf_path))


main()
