"""Telegram channel or group publisher (official Bot API, free).

Docs: https://core.telegram.org/bots/api  (sendMessage, sendPhoto)
"""

from pathlib import Path

import httpx

from app.config import get_settings
from app.services.publishers.base import PublishResult, Publisher
from app.utils.http_client import new_client

API = "https://api.telegram.org"
MAX_MESSAGE = 4096
MAX_CAPTION = 1024


class TelegramPublisher(Publisher):
    platform = "telegram"

    def __init__(self, http_client: httpx.Client | None = None) -> None:
        self._client = http_client

    def is_configured(self) -> bool:
        settings = get_settings()
        return bool(settings.telegram_bot_token and settings.telegram_chat_id)

    def _post(self, method: str, **kwargs) -> httpx.Response:
        settings = get_settings()
        client = self._client or new_client()
        try:
            # The token is part of the URL, so errors below never print the URL.
            return client.post(f"{API}/bot{settings.telegram_bot_token}/{method}", timeout=30.0, **kwargs)
        finally:
            if self._client is None:
                client.close()

    def publish(self, text: str, image_path: str | None = None, image_alt: str | None = None) -> PublishResult:
        chat_id = get_settings().telegram_chat_id
        try:
            if image_path and Path(image_path).is_file() and len(text) <= MAX_CAPTION:
                response = self._post(
                    "sendPhoto", data={"chat_id": chat_id, "caption": text},
                    files={"photo": Path(image_path).read_bytes()},
                )  # fmt: skip
            else:
                if image_path and Path(image_path).is_file():
                    photo = self._post("sendPhoto", data={"chat_id": chat_id}, files={"photo": Path(image_path).read_bytes()})
                    if photo.status_code != 200:
                        return self._failure(photo)
                response = self._post("sendMessage", data={"chat_id": chat_id, "text": text[:MAX_MESSAGE]})
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            return PublishResult(ok=False, retryable=True, error=f"Could not connect to Telegram ({type(exc).__name__}).")
        except httpx.HTTPError as exc:
            return PublishResult(
                ok=False, outcome_unknown=True,
                error=f"The connection broke after sending ({type(exc).__name__}). The post may be live.",
            )  # fmt: skip

        if response.status_code == 200:
            message_id = response.json().get("result", {}).get("message_id")
            return PublishResult(ok=True, external_id=str(message_id) if message_id else None)
        return self._failure(response)

    @staticmethod
    def _failure(response: httpx.Response) -> PublishResult:
        try:
            detail = str(response.json().get("description", ""))[:200]
        except ValueError:
            detail = ""
        message = f"Telegram answered {response.status_code}. {detail}".strip()
        if response.status_code == 429:
            return PublishResult(ok=False, retryable=True, error=message)
        if response.status_code >= 500:
            return PublishResult(ok=False, outcome_unknown=True, error=message + " The post may be live.")
        return PublishResult(ok=False, error=message)
