"""Record staff data access without copying personal content or search terms."""
from __future__ import annotations

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.repositories import audit


class AuditUnavailable(AppError):
    status_code = 503
    code = "audit_unavailable"


def record(db: Session, actor_id: int, action: str, target_type: str,
           target_id: str | int = "", *, ids=(), fields=(), format: str = "json",
           outcome: str = "provided") -> None:
    """Called only after read/serialization, before returning protected data.

    Use the existing audit schema. Fail closed if the audit cannot be committed.
    Refuse to accidentally commit unrelated pending business changes.
    """
    if db.new or db.dirty or db.deleted:
        raise AuditUnavailable("접근 기록을 저장할 수 없습니다. 잠시 후 다시 시도하세요")
    identifiers = [str(value) for value in ids]
    try:
        audit.add(db, actor_id, action, target_type, target_id,
                  {"record_ids": identifiers, "count": len(identifiers),
                   "fields": list(fields), "format": format, "outcome": outcome})
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise AuditUnavailable("접근 기록을 저장할 수 없습니다. 잠시 후 다시 시도하세요") from None
