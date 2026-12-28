from collections.abc import AsyncGenerator, MutableSequence, Sequence

from draive import MultimodalContent, State, Step, StepState, Toolbox, ctx, step, tool

from integrations.pdf import PDFPage

__all__ = (
    "TranscribedDocument",
    "transcription",
)


class TranscribedDocument(State):
    """Artifact of the transcription, which the following steps read."""

    pages: Sequence[str]


def transcription(
    pages: AsyncGenerator[PDFPage],
    /,
) -> Step:
    """Step turning each page, its text and picture, into a text with all it has."""

    @step
    async def transcribe(state: StepState) -> StepState:
        transcribed: MutableSequence[str] = []

        @tool(description="Access the contents of the previous page")
        async def previous_page() -> str:
            return transcribed[-1] if transcribed else "N/A"

        async with ctx.closing(pages):
            # one after another - each page may need the previous one
            async for page in pages:
                number: int = len(transcribed)
                content: MultimodalContent = await (
                    Step.looping_completion(
                        instructions=TRANSCRIPTION_INSTRUCTION,
                        tools=Toolbox.of(previous_page),
                        output="text",
                        input=MultimodalContent.of(
                            f'<DOCUMENT page="{number}">\n<TEXT>\n',
                            page.text,
                            "\n</TEXT>\n<RENDER>\n",
                            page.render,
                            "\n</RENDER>\n</DOCUMENT>",
                        ),
                    )
                    .with_retry(limit=2)
                    .run()
                )
                transcribed.append(
                    f'<DOCUMENT page="{number}">\n{content.to_str()}\n</DOCUMENT>',
                )

        return state.updating_artifacts(TranscribedDocument(pages=transcribed))

    return transcribe


TRANSCRIPTION_INSTRUCTION: str = """\
Carefully examine the DOCUMENT, then provide a detailed and complete text representation\
 of the DOCUMENT contents without any additional comments.
Use any appropriate formatting to make the result as readable as possible.
Include all possible details that can be read and represented by text including image descriptions\
 unreadable parts or missing elements and page continuations.
Never make up or assume any information that is not explicitly stated within the DOCUMENT.

You may access the previous page content using a dedicated tool when need to contextualize\
 content split between two pages.

Make sure to include all visible elements in the result.
"""
