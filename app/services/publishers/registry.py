"""All platform publishers in one place."""

from sqlalchemy import Engine

from app.services.linkedin.publisher import LinkedInPublisher
from app.services.meta.facebook import FacebookPublisher
from app.services.meta.instagram import InstagramPublisher
from app.services.publishers.base import Publisher
from app.services.publishers.telegram import TelegramPublisher


def build_publishers(engine: Engine) -> dict[str, Publisher]:
    """WhatsApp and Threads are not here: see docs/PROGRESS.md for why."""
    return {
        "linkedin": LinkedInPublisher(engine),
        "telegram": TelegramPublisher(),
        "facebook": FacebookPublisher(engine),
        "instagram": InstagramPublisher(engine),
    }
