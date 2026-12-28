from io import BytesIO
from typing import Final

from PIL.Image import Image, Resampling

__all__ = ("image_png",)

# what models accept, with a margin - larger images are refused or scaled down by the provider
_MAX_SIZE: Final[tuple[int, int]] = (2048, 2048)
_MAX_BYTES: Final[int] = 3_000_000


def image_png(image: Image, /) -> bytes:
    """PNG of the image, scaled down to what models accept."""
    scaled: Image = image.copy()
    scaled.thumbnail(_MAX_SIZE, Resampling.LANCZOS)
    while len(data := _png(scaled)) > _MAX_BYTES:
        ratio: float = (_MAX_BYTES / len(data)) ** 0.5
        scaled = scaled.resize(
            (int(scaled.width * ratio), int(scaled.height * ratio)),
            Resampling.LANCZOS,
        )

    return data


def _png(image: Image, /) -> bytes:
    output: BytesIO = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()
