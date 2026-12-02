"""Small shared types for request/response models."""
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, PlainSerializer

from app.core.clock import MY_TZ
from app.core.money import Money  # noqa: F401  (re-exported)


def _iso_my(d: datetime | None):
    return None if d is None else d.astimezone(MY_TZ).isoformat(timespec="seconds")


# Times are sent as ISO 8601 with the Malaysia offset, e.g. 2026-11-19T12:30:00+08:00
MyTime = Annotated[datetime, PlainSerializer(_iso_my, return_type=str)]


def _strip(v: str) -> str:
    return v.strip() if isinstance(v, str) else v


Text = Annotated[str, AfterValidator(_strip)]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Message(BaseModel):
    message: str


def required(value: str | None, label: str) -> str:
    if value is None or not str(value).strip():
        raise ValueError(f"{label} is required.")
    return str(value).strip()
