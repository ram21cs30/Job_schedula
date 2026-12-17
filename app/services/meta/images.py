"""Prepare an image for Instagram. It must be a JPEG within Meta's size and shape limits."""

import io
from pathlib import Path

from PIL import Image, UnidentifiedImageError

MIN_WIDTH, MAX_WIDTH = 320, 1440
MIN_RATIO, MAX_RATIO = 4 / 5, 1.91  # width divided by height, from 4:5 (tall) to 1.91:1 (wide)
MAX_BYTES = 8_000_000


class ImageProblem(ValueError):
    """The image cannot be used for Instagram. Retrying will not help."""


def to_instagram_jpeg(path: str | Path) -> bytes:
    try:
        image = Image.open(path)
        image.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise ImageProblem("The image file cannot be read.") from exc

    width, height = image.size
    ratio = width / height
    if not MIN_RATIO <= ratio <= MAX_RATIO:
        raise ImageProblem(
            f"Instagram accepts pictures from 4:5 to 1.91:1. This one is {width}x{height} ({ratio:.2f}:1). "
            "Create the image card again as a square."
        )
    if width < MIN_WIDTH:
        raise ImageProblem(f"The image is {width} pixels wide. Instagram needs at least {MIN_WIDTH}.")
    if width > MAX_WIDTH:
        image = image.resize((MAX_WIDTH, round(height * MAX_WIDTH / width)), Image.LANCZOS)

    if image.mode in ("RGBA", "LA", "P"):  # JPEG has no transparency
        background = Image.new("RGB", image.size, "white")
        background.paste(image.convert("RGBA"), mask=image.convert("RGBA").split()[-1])
        image = background
    else:
        image = image.convert("RGB")

    for quality in (92, 85, 75, 60):
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=quality, optimize=True)
        if buffer.tell() <= MAX_BYTES:
            return buffer.getvalue()
    raise ImageProblem("The image is larger than 8 MB even after compression.")
