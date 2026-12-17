"""Encrypt AI provider API keys stored in the database. Same key and scheme as every other provider."""

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings


class EncryptionNotConfigured(Exception):
    """TOKEN_ENCRYPTION_KEY is missing or invalid."""


def _fernet(key: str | None = None) -> Fernet:
    key = key if key is not None else get_settings().token_encryption_key
    if not key:
        raise EncryptionNotConfigured(
            "TOKEN_ENCRYPTION_KEY is not set. Run 'python scripts/generate_key.py' and put the line in .env."
        )
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError) as exc:
        raise EncryptionNotConfigured("TOKEN_ENCRYPTION_KEY is not a valid key.") from exc


def encrypt(value: str, key: str | None = None) -> str:
    return _fernet(key).encrypt(value.encode()).decode()


def decrypt(token: str, key: str | None = None) -> str:
    try:
        return _fernet(key).decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise EncryptionNotConfigured(
            "Stored key cannot be decrypted (the encryption key changed). Save the API key again."
        ) from exc
