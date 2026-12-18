"""Settings endpoints. Every setting is validated by the same model the workers use."""

import time
from urllib.parse import urlsplit
from zoneinfo import available_timezones

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import Engine

from app.api.security import auth_guard
from app.config import get_settings
from app.database.models import PLATFORMS
from app.database.session import get_engine, get_session
from app.database.settings_store import load_settings, save_settings
from app.services.ai_content import credentials as ai_credentials
from app.services.ai_content.base import AIProviderError
from app.services.ai_content.registry import PROVIDERS
from app.services.ai_content.settings import AI_KEY, AISettings, installed_ollama_models, provider_from_settings
from app.services.ai_content.styles import STYLES
from app.services.automation.settings import AUTOMATION_KEY, AutomationSettings
from app.services.canva import credentials as canva_credentials
from app.services.canva import oauth as canva_oauth
from app.services.job_discovery.config import DISCOVERY_KEY, DiscoveryConfig
from app.services.linkedin import credentials, oauth
from app.services.linkedin.client import LinkedInAPIError, LinkedInClient
from app.services.meta import discovery as meta_discovery
from app.services.meta import settings as meta_settings
from app.services.meta.graph import GraphClient, GraphError
from app.services.publishers.telegram import TelegramPublisher
from app.services.scheduling.settings import DAY_NAMES, SCHEDULE_KEY, ScheduleSettings

router = APIRouter(prefix="/api/settings", tags=["settings"], dependencies=[Depends(auth_guard)])

MODELS = {
    "discovery": (DISCOVERY_KEY, DiscoveryConfig),
    "schedule": (SCHEDULE_KEY, ScheduleSettings),
    "automation": (AUTOMATION_KEY, AutomationSettings),
    "ai": (AI_KEY, AISettings),
}


class OrganizationBody(BaseModel):
    org_id: str
    name: str | None = None


class BrandTemplateBody(BaseModel):
    template_id: str
    name: str | None = None


class AIKeyBody(BaseModel):
    provider: str
    api_key: str


class MetaCheckBody(BaseModel):
    page_id: str = ""
    instagram_id: str = ""


class MetaSelectBody(BaseModel):
    page_id: str
    page_name: str = ""
    instagram_id: str = ""
    instagram_username: str = ""


@router.get("/options")
def options():
    return {
        "platforms": [p for p in PLATFORMS if p in ("linkedin", "facebook", "instagram", "telegram")],
        "styles": [{"key": s.key, "label": s.label} for s in STYLES.values() if s.per_job],
        "timezones": sorted(available_timezones()),
        "day_names": DAY_NAMES,
    }


# ---------- AI helpers (declared before the generic route) ----------


@router.get("/ai/models")
def ai_models():
    return {"installed": installed_ollama_models()}


@router.get("/ai/providers")
def ai_providers(engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        return {
            "providers": [
                {
                    "id": info.id,
                    "label": info.label,
                    "needs_api_key": info.needs_api_key,
                    "has_api_key": ai_credentials.has_api_key(s, info.id) if info.needs_api_key else True,
                    "default_model": info.default_model,
                    "hint": info.hint,
                    "docs_url": info.docs_url,
                }
                for info in PROVIDERS.values()
            ]
        }


@router.post("/ai/key")
def save_ai_key(body: AIKeyBody, engine: Engine = Depends(get_engine)):
    if body.provider not in PROVIDERS:
        raise HTTPException(status_code=404, detail=f"Unknown AI provider '{body.provider}'.")
    if not PROVIDERS[body.provider].needs_api_key:
        raise HTTPException(status_code=400, detail=f"{PROVIDERS[body.provider].label} does not use an API key.")
    with get_session(engine) as s:
        try:
            ai_credentials.set_api_key(s, body.provider, body.api_key)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"saved": True}


@router.delete("/ai/key/{provider}")
def remove_ai_key(provider: str, engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        ai_credentials.clear_api_key(s, provider)
    return {"saved": False}


@router.post("/ai/test")
def ai_test(engine: Engine = Depends(get_engine)):
    started = time.time()
    try:
        text = provider_from_settings(engine).generate(
            "Write one short sentence announcing a Python developer opening."
        )
    except (ValueError, AIProviderError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"text": text, "seconds": round(time.time() - started, 1)}


# ---------- LinkedIn and Telegram ----------


def _login_url() -> str:
    parts = urlsplit(get_settings().linkedin_redirect_uri)
    return f"{parts.scheme}://{parts.netloc}/auth/linkedin/login"


def _linkedin_state(engine) -> dict:
    settings = get_settings()
    with get_session(engine) as s:
        status = credentials.connection_status(s)
    return {
        "app_keys_set": oauth.is_configured(),
        "encryption_key_set": bool(settings.token_encryption_key),
        "connected": status.connected,
        "expired": status.expired,
        "days_left": status.days_left,
        "has_refresh_token": status.has_refresh_token,
        "organization_id": status.organization_id,
        "organization_name": status.organization_name,
        "scope": status.scope,
        "requested_scopes": settings.linkedin_scopes,
        "api_version": settings.linkedin_api_version,
        "login_url": _login_url(),
        "can_login": oauth.is_configured() and bool(settings.token_encryption_key),
    }


@router.get("/linkedin/status")
def linkedin_status(engine: Engine = Depends(get_engine)):
    return _linkedin_state(engine)


@router.post("/linkedin/find-pages")
def find_pages(engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        token = credentials.get_access_token(s)
    try:
        return {"pages": LinkedInClient(token, get_settings().linkedin_api_version).list_admin_organizations()}
    except LinkedInAPIError as exc:
        raise ValueError(str(exc)) from exc


@router.post("/linkedin/organization")
def choose_page(body: OrganizationBody, engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        credentials.set_organization(s, body.org_id, body.name)
    return _linkedin_state(engine)


@router.post("/linkedin/disconnect")
def disconnect(engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        if not credentials.disconnect(s):
            raise HTTPException(status_code=404, detail="Not connected.")
    return _linkedin_state(engine)


# ---------- Canva ----------


def _canva_login_url() -> str:
    parts = urlsplit(get_settings().canva_redirect_uri)
    return f"{parts.scheme}://{parts.netloc}/auth/canva/login"


def _canva_state(engine) -> dict:
    settings = get_settings()
    with get_session(engine) as s:
        status = canva_credentials.connection_status(s)
    return {
        "app_keys_set": canva_oauth.is_configured(),
        "encryption_key_set": bool(settings.token_encryption_key),
        "connected": status.connected,
        "expired": status.expired,
        "has_refresh_token": status.has_refresh_token,
        "brand_templates": [{"template_id": t.template_id, "name": t.name} for t in status.brand_templates],
        "scope": status.scope,
        "login_url": _canva_login_url(),
        "can_login": canva_oauth.is_configured() and bool(settings.token_encryption_key),
    }


@router.get("/canva/status")
def canva_status(engine: Engine = Depends(get_engine)):
    return _canva_state(engine)


@router.post("/canva/brand-template")
def canva_brand_template(body: BrandTemplateBody, engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        canva_credentials.add_brand_template(s, body.template_id, body.name)
    return _canva_state(engine)


@router.delete("/canva/brand-template/{template_id}")
def canva_remove_brand_template(template_id: str, engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        canva_credentials.remove_brand_template(s, template_id)
    return _canva_state(engine)


@router.post("/canva/disconnect")
def canva_disconnect(engine: Engine = Depends(get_engine)):
    with get_session(engine) as s:
        if not canva_credentials.disconnect(s):
            raise HTTPException(status_code=404, detail="Not connected.")
    return _canva_state(engine)


# ---------- Meta (Instagram and Facebook) ----------


def _meta_state(engine) -> dict:
    settings = get_settings()
    with get_session(engine) as s:
        ids = meta_settings.resolve(s)
    token = bool(settings.meta_access_token)
    return {
        "token_set": token,
        "app_secret_set": bool(settings.meta_app_secret),
        "api_version": settings.meta_api_version,
        "page_id": ids.page_id,
        "page_name": ids.page_name,
        "instagram_id": ids.instagram_id,
        "instagram_username": ids.instagram_username,
        "ids_from_env": {"page": bool(settings.meta_page_id.strip()), "instagram": bool(settings.meta_instagram_id.strip())},
        "facebook_ready": token and bool(ids.page_id),
        "instagram_ready": token and bool(ids.page_id and ids.instagram_id),
    }


@router.get("/meta/status")
def meta_status(engine: Engine = Depends(get_engine)):
    """What is set up. Never includes the token."""
    return _meta_state(engine)


@router.post("/meta/discover")
def meta_discover(engine: Engine = Depends(get_engine)):
    """Read-only: ask Meta which Pages and Instagram accounts the token can reach, and which permissions it has."""
    settings = get_settings()
    if not settings.meta_access_token:
        raise ValueError("META_ACCESS_TOKEN is not set in .env. Add it, then restart the app.")
    found = meta_discovery.discover(GraphClient(settings.meta_access_token))
    return {
        "identity": found.identity,
        "pages": found.pages,
        "instagram_accounts": found.instagram_accounts,
        "permissions": found.permissions,
        "notes": found.notes,
    }


@router.post("/meta/check")
def meta_check(body: MetaCheckBody, engine: Engine = Depends(get_engine)):
    """Read-only: check a Page id and an Instagram id you typed. Fills in the Instagram linked to the Page."""
    settings = get_settings()
    if not settings.meta_access_token:
        raise ValueError("META_ACCESS_TOKEN is not set in .env. Add it, then restart the app.")
    ids = meta_settings.MetaSettings(page_id=body.page_id, instagram_id=body.instagram_id)  # ids must be numbers
    if not ids.page_id and not ids.instagram_id:
        raise ValueError("Type a Page id or an Instagram id to check.")
    found = meta_discovery.check_ids(GraphClient(settings.meta_access_token), ids.page_id, ids.instagram_id)
    return {
        "page": found.page, "instagram": found.instagram, "instagram_from_page": found.instagram_from_page,
        "can_post_to_page": found.can_post_to_page, "notes": found.notes,
    }


@router.post("/meta/select")
def meta_select(body: MetaSelectBody, engine: Engine = Depends(get_engine)):
    value = meta_settings.MetaSettings(**body.model_dump())  # checks that ids are numbers
    if not value.page_id:
        raise ValueError("Choose a Facebook Page. Instagram posting needs it too.")
    with get_session(engine) as s:
        save_settings(s, meta_settings.META_KEY, value)
    return _meta_state(engine)


@router.get("/telegram")
def telegram_status():
    return {"configured": TelegramPublisher().is_configured()}


# ---------- generic saved settings ----------


@router.get("/{name}")
def read_setting(name: str, engine: Engine = Depends(get_engine)):
    if name not in MODELS:
        raise HTTPException(status_code=404, detail=f"Unknown setting '{name}'.")
    key, model = MODELS[name]
    with get_session(engine) as s:
        return load_settings(s, key, model).model_dump(mode="json")


@router.put("/{name}")
def write_setting(name: str, body: dict = Body(...), engine: Engine = Depends(get_engine)):
    if name not in MODELS:
        raise HTTPException(status_code=404, detail=f"Unknown setting '{name}'.")
    key, model = MODELS[name]
    value = model(**body)  # a ValidationError becomes a clear 422
    with get_session(engine) as s:
        save_settings(s, key, value)
    return value.model_dump(mode="json")
