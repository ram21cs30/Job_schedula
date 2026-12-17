"""Stores one encrypted API key per cloud AI provider (Groq, Gemini ...)."""

from sqlalchemy.orm import Session

from app.database.models import AICredential
from app.services.ai_content.crypto import decrypt, encrypt


def set_api_key(session: Session, provider: str, api_key: str) -> None:
    api_key = api_key.strip()
    if not api_key:
        raise ValueError("Paste an API key.")
    row = session.get(AICredential, provider)
    enc = encrypt(api_key)
    if row is None:
        session.add(AICredential(provider=provider, api_key_enc=enc))
    else:
        row.api_key_enc = enc
    session.flush()


def get_api_key(session: Session, provider: str) -> str | None:
    row = session.get(AICredential, provider)
    if row is None:
        return None
    return decrypt(row.api_key_enc)


def has_api_key(session: Session, provider: str) -> bool:
    return session.get(AICredential, provider) is not None


def clear_api_key(session: Session, provider: str) -> None:
    row = session.get(AICredential, provider)
    if row is not None:
        session.delete(row)
        session.flush()
