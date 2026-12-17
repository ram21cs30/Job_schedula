"""AI model choice, editable from the dashboard."""

import logging

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import Engine

from app.config import get_settings
from app.database.session import get_session
from app.database.settings_store import load_settings
from app.services.ai_content import credentials as ai_credentials
from app.services.ai_content.base import AIProvider
from app.services.ai_content.registry import PROVIDERS

logger = logging.getLogger(__name__)

AI_KEY = "ai"

_OPENAI_COMPATIBLE_BASE_URLS = {
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}


class AISettings(BaseModel):
    provider: str = "ollama"
    model: str = Field(default_factory=lambda: get_settings().ollama_model, min_length=1)
    timeout_seconds: float = Field(default=300.0, ge=10, le=1800)


def provider_from_settings(engine: Engine | None = None) -> AIProvider:
    """The saved dashboard choice wins. Without one, Ollama from .env is used."""
    from app.services.ai_content.gemini_provider import GeminiProvider
    from app.services.ai_content.ollama_provider import OllamaProvider
    from app.services.ai_content.openai_compatible_provider import OpenAICompatibleProvider

    saved = AISettings()
    if engine is not None:
        with get_session(engine) as session:
            saved = load_settings(session, AI_KEY, AISettings)

    info = PROVIDERS.get(saved.provider)
    if info is None:
        raise ValueError(f"Unknown AI provider '{saved.provider}'. Supported: {', '.join(PROVIDERS)}")

    if saved.provider == "ollama":
        return OllamaProvider(
            base_url=get_settings().ollama_base_url, model=saved.model, timeout=saved.timeout_seconds
        )

    if engine is None:
        raise ValueError(f"{info.label} needs a database connection to read its saved API key.")
    with get_session(engine) as session:
        api_key = ai_credentials.get_api_key(session, saved.provider)
    if not api_key:
        raise ValueError(f"{info.label} has no API key saved yet. Add one in Settings.")

    if saved.provider == "gemini":
        return GeminiProvider(api_key=api_key, model=saved.model, timeout=saved.timeout_seconds)
    return OpenAICompatibleProvider(
        base_url=_OPENAI_COMPATIBLE_BASE_URLS[saved.provider],
        api_key=api_key,
        model=saved.model,
        timeout=saved.timeout_seconds,
        label=info.label,
    )


def installed_ollama_models(timeout: float = 3.0) -> list[str]:
    """Models downloaded in Ollama. Empty when Ollama is not running."""
    try:
        response = httpx.get(f"{get_settings().ollama_base_url.rstrip('/')}/api/tags", timeout=timeout)
        return sorted(m["name"] for m in response.json().get("models", []))
    except (httpx.HTTPError, ValueError, KeyError):
        return []
