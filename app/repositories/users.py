from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, load_only

from app.models import User


def get(db: Session, user_id: int) -> User | None:
    return db.get(User, user_id)


def get_for_update(db: Session, user_id: int) -> User | None:
    return db.scalar(select(User).where(User.id == user_id).with_for_update()
                     .execution_options(populate_existing=True))


def active_role_matches(db: Session, user_id: int, role: str) -> bool:
    stmt = (select(User.id).where(User.id == user_id, User.role == role, User.is_active.is_(True))
            .with_for_update(read=True))
    return db.scalar(stmt) is not None


def active_student(db: Session, user_id: int) -> User | None:
    return db.scalar(select(User).where(User.id == user_id, User.role == "student", User.is_active.is_(True))
                     .with_for_update(read=True).execution_options(populate_existing=True))


def get_by_sub(db: Session, sub: str) -> User | None:
    return db.execute(select(User).where(User.google_sub == sub)).scalar_one_or_none()


def get_by_email(db: Session, email: str) -> User | None:
    return db.execute(select(User).where(User.email == email)).scalar_one_or_none()


def list_users(db: Session, role: str | None = None, q: str | None = None,
               *, recent_first: bool = False, limit: int | None = None, offset: int = 0) -> list[User]:
    first = User.last_login_at.desc().nulls_last() if recent_first else User.role.desc()
    stmt = (select(User).options(load_only(User.id, User.name, User.email, User.role, User.is_active,
                                           User.created_at, User.last_login_at))
            .where(*_filters(role, q)).order_by(first, User.name, User.id))
    if limit is not None:
        stmt = stmt.limit(limit).offset(offset)
    return list(db.execute(stmt).scalars())


def _filters(role: str | None, q: str | None):
    if role:
        yield User.role == role
    if q and (query := q.strip().lower()):
        yield or_(func.lower(User.email).contains(query, autoescape=True),
                  func.lower(User.name).contains(query, autoescape=True))


def count_users(db: Session, role: str | None, q: str | None) -> int:
    return db.scalar(select(func.count()).select_from(User).where(*_filters(role, q)))


def student_choices(db: Session, query: str | None, *, limit: int | None = None, offset: int = 0) -> list[dict]:
    stmt = (select(User.id, User.name, User.email)
            .where(User.is_active.is_(True), *_filters("student", query))
            .order_by(User.name, User.id))
    if limit is not None:
        stmt = stmt.limit(limit).offset(offset)
    return [dict(row) for row in db.execute(stmt).mappings()]


def lock_active_admins(db: Session) -> list[User]:
    """활성 관리자 행을 잠근다 (PostgreSQL). 마지막 관리자 강등 경쟁 상태 방지."""
    stmt = (
        select(User)
        .where(User.role == "admin", User.is_active.is_(True))
        .order_by(User.id)
        # FOR NO KEY UPDATE serializes admin decisions while allowing FK
        # references (including inbox rows for admins) from concurrent writes.
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )
    return list(db.execute(stmt).scalars())


def count_active_admins(db: Session) -> int:
    return db.execute(
        select(func.count()).select_from(User).where(User.role == "admin", User.is_active.is_(True))
    ).scalar_one()
