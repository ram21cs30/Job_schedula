"""Turn a job (or a roundup of jobs) into a post image, trying Canva routes in priority order
and falling back to the next one. The caller (app.services.media.service) falls back further,
to the local PIL card generator, when this returns None.

Priority, highest first:
 1. AI video, generated from scratch       -> not available (see note below)
 2. AI image, generated from scratch, then placed into your Brand Template -> works, via Canva MCP
 3. Your existing Brand Template, autofilled with just text and exported   -> works, plain REST

Why there is no AI video route:
 Canva has no video-generation endpoint yet, in the plain REST API or in MCP. _try_ai_video
 stays a stub (raises _NotAvailable) until Canva ships one.

How AI image (route 2) works:
 Canva MCP's generate-image tool (app/services/canva/mcp_client.py) makes a brand-new image
 from a text prompt, using the SAME OAuth login as everything else here. It needs one extra
 one-time step: in the Canva developer portal, Outside Canva > Configuration > Integration
 methods > turn ON "Canva MCP". The generated image is then placed in your Brand Template's
 "photo" field (if it has one) alongside the usual text fields, and exported like route 3.
 If your template has no "photo" field, or the MCP call fails for any reason, this route is
 skipped and route 3 (text only) runs instead -- never a crash, just a quieter result.
"""

import logging
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.job import JobData
from app.services.canva import credentials, mcp_client
from app.services.canva.client import CanvaAPIError, CanvaClient
from app.services.canva.credentials import NeedsReauthorization
from app.services.canva.mcp_client import McpError
from app.services.canva.oauth import OAuthError
from app.services.media import cards

logger = logging.getLogger(__name__)

SKIP = (CanvaAPIError, NeedsReauthorization, OAuthError, McpError)  # try the next route instead


class _NotAvailable(Exception):
    """This route is not set up or not usable yet. Treated the same as any other skip."""


def _card_data(card: cards.Card) -> dict:
    bits = [b for b in (card.location, card.work_mode, card.experience) if b]
    if card.roles:
        bits = [f"{t} @ {c}" for t, c in card.roles]
    return {
        "title": {"type": "text", "text": card.title[:200]},
        "company": {"type": "text", "text": card.company[:200]},
        "details": {"type": "text", "text": " | ".join(bits)[:300]},
        "brand": {"type": "text", "text": card.brand[:100]},
    }


def _image_prompt(card: cards.Card) -> str:
    subject = f"{len(card.roles)} new job openings" if card.roles else f"a {card.title} opening at {card.company}"
    return f"Professional, modern announcement graphic (no readable text, no logos) for {subject}, clean corporate style."


def _pick_template(session: Session) -> str:
    status = credentials.connection_status(session)
    if not status.connected:
        raise _NotAvailable("Not logged in to Canva.")
    template_id = credentials.pick_brand_template_id(session)
    if not template_id:
        raise _NotAvailable("No Brand Template id saved in Settings > Canva.")
    return template_id


def _try_ai_video(session: Session, card: cards.Card, dest: Path, *, video: bool) -> Path:
    raise _NotAvailable("AI video generation does not exist yet in Canva's API (REST or MCP).")


def _try_ai_image(session: Session, card: cards.Card, dest: Path, *, video: bool) -> Path:
    template_id = _pick_template(session)
    token = credentials.get_access_token(session)
    media_id = mcp_client.generate_image(token, _image_prompt(card))
    data = _card_data(card)
    data["photo"] = {"type": "image", "asset_id": media_id}
    client = CanvaClient(token)
    design_id = client.autofill(template_id, data)
    urls = client.export(design_id, {"type": "mp4", "quality": "horizontal_1080p"} if video else {"type": "png"})
    if not urls:
        raise CanvaAPIError("Canva export returned no file.")
    return client.download(urls[0], dest)


def _try_autofill_template(session: Session, card: cards.Card, dest: Path, *, video: bool) -> Path:
    template_id = _pick_template(session)
    token = credentials.get_access_token(session)
    client = CanvaClient(token)
    design_id = client.autofill(template_id, _card_data(card))
    fmt = {"type": "mp4", "quality": "horizontal_1080p"} if video else {"type": "png"}
    urls = client.export(design_id, fmt)
    if not urls:
        raise CanvaAPIError("Canva export returned no file.")
    return client.download(urls[0], dest)


ROUTES = (_try_ai_video, _try_ai_image, _try_autofill_template)


def generate_post_media(
    session: Session, jobs: list[JobData], brand: str, dest: Path, *, roundup: bool = False, video: bool = False
) -> tuple[Path, str] | None:
    """Try Canva routes in priority order. Returns (file_path, alt_text), or None if every
    route was unavailable or failed, so the caller should fall back to a local card."""
    if not get_settings().canva_client_id:
        return None  # Canva not set up at all; skip quietly

    card = cards.card_for_roundup(jobs, brand) if roundup else cards.card_from_job(jobs[0], brand)

    for route in ROUTES:
        try:
            path = route(session, card, dest, video=video)
            return path, cards.alt_text(card)[:500]
        except _NotAvailable as exc:
            logger.debug("Canva route %s skipped: %s", route.__name__, exc)
        except SKIP as exc:
            logger.warning("Canva route %s failed, trying the next one: %s", route.__name__, exc)
    return None
