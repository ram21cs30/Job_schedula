"""Attach an image card to a saved post."""

import logging
import random
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.models import GeneratedPost, Job
from app.services.ai_content.posts import EDITABLE, PostLockedError
from app.services.canva.generator import generate_post_media
from app.services.media import cards, library

logger = logging.getLogger(__name__)

MEDIA_DIR = Path("data/media")


def attach_image(
    session: Session,
    post_id: int,
    *,
    media_dir: Path = MEDIA_DIR,
    size: str = "square",
    template: str | None = None,
    rng: random.Random | None = None,
) -> GeneratedPost:
    """Draw a card for the post and save its path and alt text."""
    post = session.get(GeneratedPost, post_id)
    if post is None:
        raise LookupError(f"Post {post_id} not found")
    if post.status not in EDITABLE:
        raise PostLockedError(f"Post {post.id} is '{post.status}' and can no longer be changed.")

    jobs = [j.to_job_data() for j in session.scalars(select(Job).where(Job.id.in_(post.job_ids)))]
    if not jobs:
        raise LookupError("The jobs for this post no longer exist.")
    brand = get_settings().brand_name
    is_roundup = post.style == "roundup"

    canva_dest = Path(media_dir) / f"post_{post.id}_canva.png"
    canva_result = generate_post_media(session, jobs, brand, canva_dest, roundup=is_roundup)
    if canva_result is not None:
        path, alt = canva_result
        post.image_path = str(path)
        post.image_alt = alt
        session.flush()
        logger.info("Image for post id=%s saved via Canva (%s)", post.id, path)
        return post

    card = cards.card_for_roundup(jobs, brand) if is_roundup else cards.card_from_job(jobs[0], brand)

    recent = [
        Path(p).stem.rsplit("_", 1)[-1]
        for p in session.scalars(
            select(GeneratedPost.image_path)
            .where(GeneratedPost.image_path.is_not(None), GeneratedPost.id != post.id)
            .order_by(GeneratedPost.id.desc())
            .limit(2)
        )
    ]
    chosen = template or cards.pick_template(recent, rng)
    background = library.pick_random_image(session)
    path = cards.render_card(
        card, Path(media_dir) / f"post_{post.id}_{chosen}.png", chosen, size, background
    )
    post.image_path = str(path)
    post.image_alt = cards.alt_text(card)[:500]
    session.flush()
    logger.info("Image for post id=%s saved (%s)", post.id, path)
    return post


def remove_image(session: Session, post_id: int) -> GeneratedPost:
    """Detach the image from the post. The file stays on disk."""
    post = session.get(GeneratedPost, post_id)
    if post is None:
        raise LookupError(f"Post {post_id} not found")
    post.image_path = post.image_alt = None
    session.flush()
    return post
