"""The LinkedIn Page publisher used by the queue."""

import logging
from pathlib import Path

from sqlalchemy import Engine

from app.config import get_settings
from app.database.session import get_session
from app.services.linkedin import credentials, oauth
from app.services.linkedin.client import LinkedInAPIError, LinkedInClient
from app.services.linkedin.crypto import EncryptionNotConfigured
from app.services.publishers.base import PublishResult, Publisher

logger = logging.getLogger(__name__)


class LinkedInPublisher(Publisher):
    platform = "linkedin"

    def __init__(self, engine: Engine, http_client=None) -> None:
        self.engine = engine
        self.http_client = http_client

    def is_configured(self) -> bool:
        """True only when the app keys, a saved login and a Page id all exist."""
        if not oauth.is_configured():
            return False
        try:
            with get_session(self.engine) as session:
                status = credentials.connection_status(session)
        except Exception:
            return False
        return bool(status.organization_id and (status.connected or status.has_refresh_token))

    def publish(self, text: str, image_path: str | None = None, image_alt: str | None = None) -> PublishResult:
        with get_session(self.engine) as session:
            try:
                token = credentials.get_access_token(session, client=self.http_client)
            except (credentials.NeedsReauthorization, EncryptionNotConfigured) as exc:
                return PublishResult(ok=False, error=str(exc))
            org_id = credentials.organization_id(session)
        if not org_id:
            return PublishResult(ok=False, error="No LinkedIn Page is selected. Choose one in Settings.")

        client = LinkedInClient(token, get_settings().linkedin_api_version, self.http_client)
        image_urn = None
        if image_path:
            if not Path(image_path).is_file():
                return PublishResult(ok=False, error="The post's image file is missing. Remove or recreate the image.")
            try:
                image_urn = client.upload_image(f"urn:li:organization:{org_id}", image_path)
            except LinkedInAPIError as exc:
                return PublishResult(ok=False, error=str(exc), retryable=exc.retryable)  # nothing was posted
        return client.create_post(org_id, text, image_urn, image_alt)
