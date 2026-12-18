"""A small library of your own background photos, picked at random for post cards.

No AI image generation here: you supply the photos (any source), we just store and reuse
them, text overlaid at render time (see cards.py). This needs no API key and never expires.
"""

import random
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import MediaLibraryImage

LIBRARY_DIR = Path("data/media/library")
ALLOWED_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
MAX_IMAGE_BYTES = 8 * 1024 * 1024


def add_image(session: Session, data: bytes, filename: str) -> MediaLibraryImage:
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError(f"Image is larger than {MAX_IMAGE_BYTES // (1024 * 1024)} MB.")
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise ValueError(f"Only {', '.join(sorted(ALLOWED_SUFFIXES))} images are allowed.")
    LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
    dest = LIBRARY_DIR / f"{uuid.uuid4().hex}{suffix}"
    dest.write_bytes(data)
    row = MediaLibraryImage(filename=filename[:255], path=str(dest))
    session.add(row)
    session.flush()
    return row


def remove_image(session: Session, image_id: int) -> bool:
    row = session.get(MediaLibraryImage, image_id)
    if row is None:
        return False
    Path(row.path).unlink(missing_ok=True)
    session.delete(row)
    session.flush()
    return True


def list_images(session: Session) -> list[MediaLibraryImage]:
    return list(session.scalars(select(MediaLibraryImage).order_by(MediaLibraryImage.id)))


def pick_random_image(session: Session) -> Path | None:
    """One saved photo, chosen at random so repeated posts look different. None if the library is empty."""
    candidates = [Path(row.path) for row in list_images(session)]
    candidates = [p for p in candidates if p.is_file()]
    return random.choice(candidates) if candidates else None
