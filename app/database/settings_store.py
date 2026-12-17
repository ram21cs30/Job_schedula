"""Read and write dashboard settings. Values are validated by pydantic models."""

from typing import TypeVar

from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database.models import SystemSetting

T = TypeVar("T", bound=BaseModel)


def load_settings(session: Session, key: str, model: type[T]) -> T:
    """Return saved settings, or defaults when nothing is saved or the saved data is invalid."""
    row = session.get(SystemSetting, key)
    if row is None:
        return model()
    try:
        return model(**row.value)
    except ValueError:
        return model()


def save_settings(session: Session, key: str, value: BaseModel) -> None:
    payload = value.model_dump(mode="json")
    row = session.get(SystemSetting, key)
    if row is None:
        session.add(SystemSetting(key=key, value=payload))
    else:
        row.value = payload
    session.flush()
