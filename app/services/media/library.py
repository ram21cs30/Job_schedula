"""A small library of your own background photos, picked at random for post cards.

No AI image generation here: you supply the photos (any source), we just store and reuse
them, text overlaid at render time (see cards.py). This needs no API key and never expires.
The bytes live in the database, not on disk: Render's free tier wipes local files on every
deploy, so a file saved to disk would quietly vanish the next time this service redeploys.
"""

import io
import mimetypes
import random
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import MediaLibraryImage

ALLOWED_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
MAX_IMAGE_BYTES = 8 * 1024 * 1024


def add_image(session: Session, data: bytes, filename: str) -> MediaLibraryImage:
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError(f"Image is larger than {MAX_IMAGE_BYTES // (1024 * 1024)} MB.")
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise ValueError(f"Only {', '.join(sorted(ALLOWED_SUFFIXES))} images are allowed.")
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    row = MediaLibraryImage(filename=filename[:255], content_type=content_type, data=data)
    session.add(row)
    session.flush()
    return row


def remove_image(session: Session, image_id: int) -> bool:
    row = session.get(MediaLibraryImage, image_id)
    if row is None:
        return False
    session.delete(row)
    session.flush()
    return True


def list_images(session: Session) -> list[MediaLibraryImage]:
    return list(session.scalars(select(MediaLibraryImage).order_by(MediaLibraryImage.id)))


def pick_random_image(session: Session) -> io.BytesIO | None:
    """One saved photo's bytes, chosen at random so repeated posts look different.
    None if the library is empty."""
    rows = list_images(session)
    if not rows:
        return None
    return io.BytesIO(random.choice(rows).data)
