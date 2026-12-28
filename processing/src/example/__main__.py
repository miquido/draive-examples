import argparse
from asyncio import run

from draive import MultimodalContent, Step, ctx, setup_logging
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

    setup_logging("processing")
    run(process(args.subject, pdf_path=args.pdf_path))


main()
