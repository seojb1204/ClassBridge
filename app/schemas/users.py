from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.inputs import InputModel

Role = Literal["student", "professor", "admin"]


class UserOut(BaseModel):
    id: int
    email: str
    name: str
    role: Role
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None

    model_config = {"from_attributes": True}


class UserSearchIn(InputModel):
    q: str = Field("", max_length=80)
    role: Role | None = None
    offset: int = Field(0, ge=0, le=1_000_000)
    limit: int = Field(50, ge=1, le=100)


class UserPage(BaseModel):
    items: list[UserOut]
    total: int


class MeOut(BaseModel):
    id: int
    preference_key: str
    email: str
    name: str
    role: Role
    permissions: list[str]
    csrf_token: str
    session_remaining_seconds: int
    features: dict[str, bool | str]


class AccountStateIn(InputModel):
    expected_role: Role | None = None
    expected_active: bool | None = None


class RoleChangeIn(AccountStateIn):
    role: Role


class ActiveChangeIn(AccountStateIn):
    is_active: bool


class DevLoginIn(InputModel):
    remember: bool = False
    email: str = Field(min_length=3, max_length=320)
    name: str = Field(default="", max_length=100)


class AuditOut(BaseModel):
    id: int
    actor_id: int | None
    actor_name: str | None = None
    action: str
    target_type: str
    target_id: str
    detail: dict
    at: datetime

    model_config = {"from_attributes": True}
