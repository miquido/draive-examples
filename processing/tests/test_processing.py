from collections.abc import AsyncGenerator, Sequence
from pathlib import Path
from typing import Any

import pytest
from draive import GenerativeModel, ModelToolRequest, Step, TextContent, ctx
from pypdfium2 import PdfDocument

from features.analysis import analysis
from features.transcription import transcription
from integrations.pdf import read_pdf


@pytest.fixture
def pdf(tmp_path: Path) -> Path:
    path: Path = tmp_path / "document.pdf"
    document = PdfDocument.new()
    for _ in range(2):
        document.new_page(width=200, height=100)

    document.save(path)
    return path


def _model(
    calls: list[str], *outputs: Sequence[ModelToolRequest | TextContent | Exception]
) -> GenerativeModel:
    """Model answering with the outputs one after another, repeating the last one."""

    async def generating(*, context: Any, **_: Any) -> AsyncGenerator[Any]:
        calls.append(str(context[-1]))
        for chunk in outputs[min(len(calls), len(outputs)) - 1]:
            if isinstance(chunk, Exception):
                raise chunk

            yield chunk

    return GenerativeModel(generating=generating)


def _call(tool: str, **arguments: Any) -> Sequence[ModelToolRequest]:
    return (ModelToolRequest.of(tool, tool=tool, arguments=arguments),)


@pytest.mark.asyncio
async def test_document_is_transcribed_and_analyzed(pdf: Path) -> None:
    calls: list[str] = []
    async with ctx.scope(
        "test",
        _model(
            calls,
            # transcription, the second page asks for the first one
            (TextContent.of("Page one"),),
            _call("previous_page"),
            (TextContent.of("Page two"),),
            # analysis, corrected after asking for a page which is not there
            _call("read_page", page=2),
            _call("read_page", page=1),
            _call("finish_analysis"),
            (TextContent.of("Findings"),),
        ),
    ):
        result = await Step.sequence(transcription(read_pdf(pdf)), analysis("Test")).run()

    assert result.to_str() == "Findings"
    assert "image/png" in calls[0]
    assert "Page one" in calls[2]
    assert "there are 2 pages" in calls[4]
    assert "Page two" in calls[5]
    assert len(calls) == 7


@pytest.mark.asyncio
async def test_unfinished_analysis_ends_with_what_it_found(pdf: Path) -> None:
    async with ctx.scope("test", _model([], (TextContent.of("Partial"),))):
        result = await Step.sequence(transcription(read_pdf(pdf)), analysis("Test")).run()

    assert result.to_str() == "Partial"


@pytest.mark.asyncio
async def test_failed_attempt_does_not_finish_the_analysis(pdf: Path) -> None:
    async with ctx.scope(
        "test",
        _model(
            [],
            (TextContent.of("Page one"),),
            (TextContent.of("Page two"),),
            _call("finish_analysis"),
            (RuntimeError("Model failure"),),
            (TextContent.of("Unfinished"),),
            _call("finish_analysis"),
            (TextContent.of("Findings"),),
        ),
    ):
        result = await Step.sequence(transcription(read_pdf(pdf)), analysis("Test")).run()

    assert result.to_str() == "Findings"
