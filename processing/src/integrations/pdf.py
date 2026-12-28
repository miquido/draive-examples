from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Final

from draive import Files, ResourceContent, State, asynchronous
from PIL.Image import Image
from pypdfium2 import PdfDocument, PdfPage

from integrations.images import image_png

__all__ = (
    "PDFPage",
    "read_pdf",
)

_RENDER_SCALE: Final[float] = 300 / 72  # 300 DPI, pdf units are 1/72 of an inch


class PDFPage(State):
    text: str
    render: ResourceContent


async def read_pdf(path: Path | str, /) -> AsyncGenerator[PDFPage]:
    """Pages of the document, each read once it is asked for."""
    # resolved, as `Files` refuses paths leading through symbolic links (i.e. /tmp on macOS)
    async with Files.access(Path(path).resolve()) as file:
        document: PdfDocument = PdfDocument(await file.read())

    try:
        for index in range(len(document)):
            yield await _read_page(document[index])

    finally:
        document.close()


@asynchronous  # rendering takes long enough to hold everything else running
def _read_page(page: PdfPage, /) -> PDFPage:
    # pypdfium2 has incomplete types
    text: str = page.get_textpage().get_text_bounded()  # pyright: ignore[reportUnknownMemberType]
    image: Image = page.render(scale=_RENDER_SCALE).to_pil()  # pyright: ignore
    return PDFPage(
        text=" ".join(text.split()),
        render=ResourceContent.of(
            image_png(image),  # pyright: ignore[reportUnknownArgumentType]
            mime_type="image/png",
        ),
    )
