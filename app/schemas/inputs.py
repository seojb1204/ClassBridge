"""Validation shared by input models and URL parameters before any database write."""
from datetime import datetime, timezone
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field, field_validator

from app.timeutil import KST

# Keep request values representable by both sqlite3 and PostgreSQL drivers.
MIN_INT, MAX_INT = -(2**63), 2**63 - 1
DbInt = Annotated[int, Field(ge=MIN_INT, le=MAX_INT)]


def _text(value: str) -> str:
    if "\x00" in value:
        raise ValueError("지원하지 않는 문자가 있습니다")
    value.encode("utf-8")
    return value


DbText = Annotated[str, AfterValidator(_text)]


def _check(value) -> None:
    if isinstance(value, str):
        _text(value)
    elif isinstance(value, int) and not MIN_INT <= value <= MAX_INT:
        raise ValueError("숫자 범위를 확인하세요")
    elif isinstance(value, datetime) and value.tzinfo is not None:
        try:
            value.astimezone(timezone.utc).astimezone(KST)
        except (OverflowError, ValueError):
            raise ValueError("날짜 범위를 확인하세요") from None
    elif isinstance(value, list):
        for item in value:
            _check(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            _check(key)
            _check(item)


class InputModel(BaseModel):
    @field_validator("*", mode="after")
    @classmethod
    def portable(cls, value):
        # Validate parsed types. A long student number supplied as text is not an integer ID.
        _check(value)
        return value
