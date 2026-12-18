"""Every AI provider the dashboard can offer. Add a new provider here and in settings.py."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderInfo:
    id: str
    label: str
    needs_api_key: bool
    default_model: str
    hint: str
    docs_url: str


PROVIDERS: dict[str, ProviderInfo] = {
    "ollama": ProviderInfo(
        id="ollama",
        label="Ollama (local, free)",
        needs_api_key=False,
        default_model="qwen2.5:3b",
        hint="Runs on this computer. No API key, no cost, but needs Ollama installed and running.",
        docs_url="https://ollama.com",
    ),
    "groq": ProviderInfo(
        id="groq",
        label="Groq (cloud, free tier)",
        needs_api_key=True,
        default_model="llama-3.3-70b-versatile",
        hint="Fast, generous free tier. Good when the server has no Ollama (e.g. Render).",
        docs_url="https://console.groq.com/keys",
    ),
    "gemini": ProviderInfo(
        id="gemini",
        label="Google Gemini (cloud, free tier)",
        needs_api_key=True,
        default_model="gemini-2.0-flash",
        hint="Google's API. Free tier has a daily request limit.",
        docs_url="https://aistudio.google.com/apikey",
    ),
    "openrouter": ProviderInfo(
        id="openrouter",
        label="OpenRouter (cloud, free models)",
        needs_api_key=True,
        default_model="openrouter/free",
        hint="One key, many models. 'openrouter/free' auto-picks a free model each request, so it keeps working even when OpenRouter's free lineup changes.",
        docs_url="https://openrouter.ai/keys",
    ),
}
