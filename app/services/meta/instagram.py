"""Instagram publisher (Instagram Graph API, content publishing).

Steps: 1. make a public JPEG address for the image  2. create a media container  3. wait until it is ready
       4. publish it.

Step 1: Instagram downloads the image from a public address, and this computer is not public. The image is
uploaded to your Facebook Page as an UNPUBLISHED photo (nobody sees it), Meta's own public address for it is
used, and the photo is deleted afterwards. No tunnel or hosting service is needed.
"""

import logging
import re
import time
from pathlib import Path

import httpx
from sqlalchemy import Engine

from app.config import get_settings
from app.services.meta.common import before_publish_failure, current_ids, failure, page_token
from app.services.meta.graph import GraphClient, GraphError
from app.services.meta.images import ImageProblem, to_instagram_jpeg
from app.services.publishers.base import PublishResult, Publisher

logger = logging.getLogger(__name__)

sleep = time.sleep  # tests replace this
MAX_CAPTION = 2200
MAX_HASHTAGS = 30
POLLS = 10
POLL_SECONDS = 3


def pick_image_url(images: list[dict]) -> str:
    """The biggest version that still fits Instagram's width limit."""
    usable = sorted((i for i in images if i.get("source")), key=lambda i: i.get("width", 0), reverse=True)
    fitting = [i for i in usable if 320 <= i.get("width", 0) <= 1440]
    chosen = (fitting or usable or [None])[0]
    if not chosen:
        raise GraphError("Meta did not return an address for the image.", status=502)
    return chosen["source"]


class InstagramPublisher(Publisher):
    platform = "instagram"

    def __init__(self, engine: Engine, http: httpx.Client | None = None) -> None:
        self.engine = engine
        self.http = http

    def is_configured(self) -> bool:
        if not get_settings().meta_access_token:
            return False
        try:
            ids = current_ids(self.engine)
        except Exception:
            return False
        return bool(ids.page_id and ids.instagram_id)

    @staticmethod
    def check_caption(text: str) -> str | None:
        if len(text) > MAX_CAPTION:
            return f"The caption is {len(text)} characters. Instagram allows {MAX_CAPTION}. Shorten the post."
        if len(re.findall(r"#\w+", text)) > MAX_HASHTAGS:
            return f"Instagram allows at most {MAX_HASHTAGS} hashtags."
        return None

    def _wait_until_ready(self, client: GraphClient, container: str) -> None:
        for _ in range(POLLS):
            status = client.get(container, {"fields": "status_code"}).get("status_code")
            if status in ("FINISHED", "PUBLISHED"):
                return
            if status in ("ERROR", "EXPIRED"):
                raise GraphError(f"Instagram could not process the image (status {status}).", status=400)
            sleep(POLL_SECONDS)
        raise GraphError("Instagram did not finish processing the image in time.", status=503)

    def publish(self, text: str, image_path: str | None = None, image_alt: str | None = None) -> PublishResult:
        ids = current_ids(self.engine)
        if not (ids.page_id and ids.instagram_id):
            return PublishResult(ok=False, error="Choose a Page and an Instagram account in Settings > Meta first.")
        if not image_path or not Path(image_path).is_file():
            return PublishResult(ok=False, error="Instagram posts need an image. Create an image card for this post first.")
        problem = self.check_caption(text)
        if problem:
            return PublishResult(ok=False, error=problem)
        try:
            jpeg = to_instagram_jpeg(image_path)
        except ImageProblem as exc:
            return PublishResult(ok=False, error=str(exc))

        client = GraphClient(get_settings().meta_access_token, self.http)
        token = page_token(client, ids.page_id)
        photo_id: str | None = None
        try:
            try:
                photo = client.post(
                    f"{ids.page_id}/photos", {"published": "false"},
                    files={"source": ("card.jpg", jpeg, "image/jpeg")}, token=token,
                )  # fmt: skip
                photo_id = photo["id"]
                images = client.get(photo_id, {"fields": "images"}, token=token).get("images", [])
                container = client.post(
                    f"{ids.instagram_id}/media",
                    {"image_url": pick_image_url(images), "caption": text, "alt_text": (image_alt or "")[:1000]},
                )["id"]
                self._wait_until_ready(client, container)
            except (GraphError, KeyError) as exc:
                if isinstance(exc, KeyError):
                    exc = GraphError("Meta answered in a shape this app does not know.", status=502)
                logger.warning("Instagram step failed before publishing: %s", exc)
                return before_publish_failure(exc)

            try:
                published = client.post(f"{ids.instagram_id}/media_publish", {"creation_id": container})
            except GraphError as exc:
                logger.warning("Instagram publish failed: %s", exc)
                return failure(exc)

            media_id = published.get("id")
            if not media_id:
                return PublishResult(
                    ok=False, outcome_unknown=True,
                    error="Instagram answered without a post id. The post may be live. Check your account before retrying.",
                )  # fmt: skip
            url = None
            try:
                url = client.get(media_id, {"fields": "permalink"}).get("permalink")
            except GraphError:
                pass  # the post is live, the link is only a bonus
            return PublishResult(ok=True, external_id=str(media_id), url=url)
        finally:
            if photo_id:  # the helper photo is no longer needed
                try:
                    client.delete(photo_id, token=token)
                except GraphError:
                    logger.info("Could not delete the helper photo %s (harmless)", photo_id)
