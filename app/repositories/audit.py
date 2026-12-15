from __future__ import annotations

from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session

from app.models import AuditLog, User


def add(db: Session, actor_id: int | None, action: str, target_type: str = "",
        target_id: str | int = "", detail: dict | None = None) -> None:
    db.add(AuditLog(actor_id=actor_id, action=action, target_type=target_type,
                    target_id=str(target_id), detail=detail or {}))


def list_logs(db: Session, limit: int = 100, offset: int = 0, action: str | None = None,
              before_id: int | None = None) -> list[dict]:
    # Only project the display name for actors on this page. Do not require
    # downloading every student account to resolve a handful of staff IDs.
    name = func.coalesce(func.nullif(User.name, ""), User.email).label("actor_name")
    stmt = (select(AuditLog.__table__, name).outerjoin(User, AuditLog.actor_id == User.id)
            .order_by(AuditLog.at.desc(), AuditLog.id.desc()).limit(limit).offset(offset))
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if before_id is not None:
        anchor = select(AuditLog.at).where(AuditLog.id == before_id).correlate(None).scalar_subquery()
        stmt = stmt.where(tuple_(AuditLog.at, AuditLog.id) < tuple_(anchor, before_id))
    return [dict(row) for row in db.execute(stmt).mappings()]
