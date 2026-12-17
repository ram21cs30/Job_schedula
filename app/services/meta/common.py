"""Helpers shared by the Facebook and Instagram publishers."""

from sqlalchemy import Engine

from app.database.session import get_session
from app.services.meta import settings as meta_settings
from app.services.meta.graph import GraphClient, GraphError
from app.services.publishers.base import PublishResult


def current_ids(engine: Engine) -> meta_settings.MetaSettings:
    with get_session(engine) as session:
        return meta_settings.resolve(session)


def page_token(client: GraphClient, page_id: str) -> str | None:
    """A Page needs its own token for posting. If Meta does not give one, the main token is used."""
    try:
        token = client.get(page_id, {"fields": "access_token"}).get("access_token")
    except GraphError:
        return None
    return token or None


def failure(exc: GraphError, *, created_anything_unknown: bool = True) -> PublishResult:
    """Turn an error into a result the queue understands.

    - request never sent, or Meta says slow down: safe to retry
    - connection broke after sending, or Meta server error: the post may exist, never retried by itself
    - anything else (bad token, missing permission, bad input): stops, with the reason
    """
    if exc.kind == "not_sent" or exc.rate_limited:
        return PublishResult(ok=False, retryable=True, error=str(exc))
    if created_anything_unknown and (exc.kind == "unknown" or exc.server_side):
        return PublishResult(
            ok=False, outcome_unknown=True, error=f"{exc} The post may be live. Check your account before retrying."
        )
    return PublishResult(ok=False, error=str(exc))


def before_publish_failure(exc: GraphError) -> PublishResult:
    """An error before the final 'publish' call. Nothing is live yet, so anything but a permanent error can be retried."""
    return PublishResult(ok=False, retryable=not exc.permanent, error=str(exc))
