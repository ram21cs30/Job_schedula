"""Facebook Page publisher: a text post, or a photo post with the image uploaded directly."""

import logging
from pathlib import Path

import httpx
from sqlalchemy import Engine

from app.config import get_settings
from app.services.meta.common import current_ids, failure, page_token
from app.services.meta.graph import GraphClient, GraphError
from app.services.publishers.base import PublishResult, Publisher

logger = logging.getLogger(__name__)


class FacebookPublisher(Publisher):
    platform = "facebook"

    def __init__(self, engine: Engine, http: httpx.Client | None = None) -> None:
        self.engine = engine
        self.http = http

    def is_configured(self) -> bool:
        if not get_settings().meta_access_token:
            return False
        try:
            return bool(current_ids(self.engine).page_id)
        except Exception:
            return False

    def publish(self, text: str, image_path: str | None = None, image_alt: str | None = None) -> PublishResult:
        page_id = current_ids(self.engine).page_id
        if not page_id:
            return PublishResult(ok=False, error="No Facebook Page is selected. Choose one in Settings > Meta.")
        picture = None
        if image_path:
            if not Path(image_path).is_file():
                return PublishResult(ok=False, error="The post's image file is missing. Remove or recreate the image.")
            picture = Path(image_path).read_bytes()

        client = GraphClient(get_settings().meta_access_token, self.http)
        token = page_token(client, page_id)
        try:
            if picture:
                answer = client.post(
                    f"{page_id}/photos", {"caption": text, "published": "true"},
                    files={"source": ("card.png", picture, "image/png")}, token=token,
                )  # fmt: skip
            else:
                answer = client.post(f"{page_id}/feed", {"message": text}, token=token)
        except GraphError as exc:
            logger.warning("Facebook publish failed: %s", exc)
            return failure(exc)

        post_id = answer.get("post_id") or answer.get("id")
        if not post_id:
            return PublishResult(
                ok=False, outcome_unknown=True,
                error="Meta answered without a post id. The post may be live. Check your Page before retrying.",
            )  # fmt: skip
        return PublishResult(ok=True, external_id=str(post_id), url=f"https://www.facebook.com/{post_id}")
