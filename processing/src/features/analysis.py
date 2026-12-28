from typing import Annotated, Final

from draive import (
    ModelOutput,
    MultimodalContent,
    State,
    Step,
    StepState,
    StepStream,
    Toolbox,
    ToolError,
    ctx,
    step,
    tool,
)
from draive.gemini import GeminiConfig

from features.transcription import TranscribedDocument

__all__ = ("analysis",)

# an analysis which never gets finished ends with what it found until then
_MAX_ITERATIONS: Final[int] = 8


class AnalysisFinished(State):
    """Artifact marking that the model has found all it needs."""


def analysis(subject: str) -> Step:
    """Step exploring the transcribed document until the model decides that it knows enough."""

    @step
    async def analyze(state: StepState) -> StepState:
        document: TranscribedDocument = state.get(TranscribedDocument, required=True)
        finished: bool = False

        @tool(description="Mark analysis completed when found all required details")
        async def finish_analysis() -> str:
            nonlocal finished
            finished = True
            return "Analysis has been marked as completed, provide your full final findings"

        @tool(description="Access the contents of the document page")
        async def read_page(
            page: Annotated[int, "Page number, indexed from 0"],
        ) -> str:
            if not 0 <= page < len(document.pages):
                # the model reads the message and may correct itself
                raise ToolError(
                    f"Invalid page number - there are {len(document.pages)} pages available"
                )

            return document.pages[page]

        analyzed: StepState = await Step.looping_completion(
            instructions=ANALYSIS_INSTRUCTION.format(subject=subject),
            tools=Toolbox.of(
                read_page,
                consult,
                finish_analysis,
                suggesting=True,
            ),
            input="Continue the analysis",
        ).process(state)
        return analyzed.updating_artifacts(AnalysisFinished()) if finished else analyzed

    return Step.sequence(
        Step.loop(
            # all of it is retried, so that a failed attempt can not leave it finished
            analyze.with_retry(limit=3),
            condition=_unfinished,
        ),
        _present_findings,
    )


async def _unfinished(state: StepState, iteration: int) -> bool:
    if state.get(AnalysisFinished) is not None:
        return False

    if iteration >= _MAX_ITERATIONS:  # `Step.loop` has a limit as well, but it fails there
        ctx.log_warning(f"Analysis did not finish within {_MAX_ITERATIONS} iterations")
        return False

    return True


@Step
async def _present_findings(state: StepState) -> StepStream:
    # iterations of the analysis emit nothing, the last output has all of the findings
    if isinstance(output := state.context[-1], ModelOutput):
        for part in output.content.parts:
            yield part

    yield state


@tool(
    description="Consult given subject with independent consultant without access to your knowledge"
)
async def consult(
    subject: Annotated[str, "Subject to be consulted"],
    context: Annotated[str, "Additional context required to understand the subject"],
) -> MultimodalContent:
    # the same model, only for this call thinking less
    with ctx.updating(ctx.state(GeminiConfig).updating(thinking_level="low")):
        return (
            await Step.generating_completion(
                instructions=CONSULT_INSTRUCTION,
                input=f"<SUBJECT>\n{subject}\n</SUBJECT>\n<CONTEXT>\n{context}\n</CONTEXT>",
            )
            .with_retry(limit=1)
            .run()
        )


ANALYSIS_INSTRUCTION: str = """\
You are a professional analyst.

Analyze available document providing exhaustive yet concise\
 insight and explanation including expertise and professional feedback.\
 You can access the document content using a dedicated `read_page` tool.

Focus on the requested SUBJECT to be verified and confirmed within the document contents.

<SUBJECT>
{subject}
</SUBJECT>

Provide your finding in a clear concise way. Include your reasoning and evidence.

Continue processing and analysing until fully complete.
When your analysis is fully complete mark it as complete using the `finish_analysis` tool,\
 then present your findings.
"""

CONSULT_INSTRUCTION: str = """\
You are a domain expert in all fields. Consult given SUBJECT providing exhaustive yet concise\
 insight and explanation including expertise and professional feedback.
"""
