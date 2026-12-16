"""익명 건의. 작성자·제출 시각을 저장하지 않는다 (날짜만, 한국 기준)."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, UTCDateTime

SUGGESTION_CATEGORIES = ("lecture", "assignment", "exam", "facility", "other")


class Suggestion(Base):
    __tablename__ = "suggestions"
    __table_args__ = (
        CheckConstraint(
            "category IN ('lecture','assignment','exam','facility','other')", name="ck_sugg_category"
        ),
        CheckConstraint("status IN ('new','reviewed','archived')", name="ck_sugg_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    category: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    submitted_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="new")
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    receipt_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True, index=True)
    # Only new, deliberately published board entries have a number. Older
    # public records were shared with signed-in users only.
    board_number: Mapped[str | None] = mapped_column(String(8), unique=True, index=True)
    title: Mapped[str | None] = mapped_column(String(100))
    pin_hash: Mapped[str | None] = mapped_column(String(64))
    pin_failures: Mapped[int | None]
    locked_until: Mapped[datetime | None] = mapped_column(UTCDateTime())
    revision: Mapped[int | None]
    withdrawn: Mapped[bool | None]
    deleted_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class SuggestionReply(Base):
    __tablename__ = "suggestion_replies"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    suggestion_id: Mapped[str] = mapped_column(ForeignKey("suggestions.id", ondelete="CASCADE"), index=True)
    content: Mapped[str] = mapped_column(Text)
    created_on: Mapped[date] = mapped_column(Date)
    # NULL records predate explicit delivery. A private legacy row is never a receipt reply.
    audience: Mapped[str | None] = mapped_column(String(12), nullable=True)
