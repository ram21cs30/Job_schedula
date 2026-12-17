"""Every platform (LinkedIn, Telegram ...) implements this one interface."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class PublishResult:
    ok: bool
    external_id: str | None = None
    url: str | None = None
    error: str | None = None
    # True only when we KNOW the post was not created (for example the connection failed
    # before sending, or the platform said "too many requests"). Only then is a retry safe.
    retryable: bool = False
    # True when the post may or may not exist (timeout or server error after sending).
    # Never retried automatically, because a retry could post twice.
    outcome_unknown: bool = False


class Publisher(ABC):
    platform: str

    @abstractmethod
    def is_configured(self) -> bool:
        """False when credentials are missing. The queue then waits for manual publishing."""

    @abstractmethod
    def publish(
        self, text: str, image_path: str | None = None, image_alt: str | None = None
    ) -> PublishResult:
        """Create the post. Must never raise for expected API failures, return PublishResult."""
