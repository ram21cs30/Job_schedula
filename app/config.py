"""Central settings. Values come from environment variables or the .env file."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    log_level: str = "INFO"
    timezone: str = "Asia/Kolkata"

    database_url: str = "sqlite:///data/app.db"

    ai_provider: str = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    ai_timeout_seconds: float = 300.0

    linkedin_client_id: str = ""
    linkedin_client_secret: str = ""
    linkedin_redirect_uri: str = "http://localhost:8000/auth/linkedin/callback"
    # Ask only for what your app is approved for. Asking for more makes the login fail.
    linkedin_scopes: str = "w_organization_social r_organization_social rw_organization_admin"
    linkedin_api_version: str = "202611"  # YYYYMM, LinkedIn supports each version for a year
    linkedin_organization_id: str = ""  # optional: numeric Page id, skips the lookup

    # Telegram (optional second platform): create a bot with @BotFather, add it to your channel.
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""  # for example @mychannel or a numeric id

    # Canva (post image/video from your own Brand Template). App type: "Users sign in with Canva".
    canva_client_id: str = ""
    canva_client_secret: str = ""
    canva_redirect_uri: str = "http://127.0.0.1:8000/auth/canva/callback"
    canva_scopes: str = (
        "design:content:read design:content:write design:meta:read "
        "asset:read asset:write brandtemplate:content:read brandtemplate:meta:read profile:read"
    )

    # Meta (Instagram and Facebook). A system user or Page token made in Business Settings.
    # It lives only here, never in the database or the dashboard.
    meta_access_token: str = ""
    meta_app_secret: str = ""  # optional: only needed if your app has "Require App Secret" switched on
    meta_api_version: str = "v27.0"
    meta_graph_base_url: str = "https://graph.facebook.com"
    meta_page_id: str = ""  # optional: the dashboard can find and save these two for you
    meta_instagram_id: str = ""

    # Key that encrypts stored login tokens. Make one with: python scripts/generate_key.py
    token_encryption_key: str = ""

    # Optional password for the dashboard and API write actions. Empty means no password.
    dashboard_password: str = ""

    brand_name: str = ""  # shown in the corner of image cards, for example your page name

    # Safety switches: publishing stays manual until you change these.
    auto_publish_enabled: bool = False
    require_approval: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
