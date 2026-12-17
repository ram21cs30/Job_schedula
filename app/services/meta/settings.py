"""Which Facebook Page and Instagram account to post to. The token itself stays in .env."""

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.settings_store import load_settings

META_KEY = "meta"


class MetaSettings(BaseModel):
    page_id: str = ""
    page_name: str = Field(default="", max_length=200)
    instagram_id: str = ""
    instagram_username: str = Field(default="", max_length=100)

    @field_validator("page_id", "instagram_id")
    @classmethod
    def numbers_only(cls, value: str) -> str:
        value = value.strip()
        if value and not value.isdigit():
            raise ValueError("an id is a number, for example 17841400000000000")
        return value


def resolve(session: Session) -> MetaSettings:
    """Saved choice from the dashboard. A value in .env wins over it."""
    saved = load_settings(session, META_KEY, MetaSettings)
    settings = get_settings()
    return MetaSettings(
        page_id=settings.meta_page_id.strip() or saved.page_id,
        page_name=saved.page_name,
        instagram_id=settings.meta_instagram_id.strip() or saved.instagram_id,
        instagram_username=saved.instagram_username,
    )
