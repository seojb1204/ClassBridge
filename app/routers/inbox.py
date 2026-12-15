"""An account-scoped inbox, independent of browser push registration."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.auth import Principal, require
from app.core.errors import Forbidden, NotFound
from app.core.permissions import P
from app.db import get_db, utcnow
from app.models.inbox import InboxNotification
from app.schemas.inputs import DbInt
from app.services.inbox import BOOKING_ACTIONS, booking_targets, public_item

router = APIRouter(prefix="/api/inbox", tags=["inbox"])


def staff(p: Principal = Depends(require(P.BOOKING_MANAGE))):
    if p.role not in ("professor", "admin"):
        raise Forbidden("교수자·관리자 알림함입니다")
    return p


@router.get("")
def listing(p: Principal = Depends(staff), db: Session = Depends(get_db),
            limit: int = Query(100, ge=1, le=100), before_id: int | None = Query(None, ge=1, le=2_147_483_647),
            unread_only: bool = False):
    # "Newest" means most recently available, not insertion/receipt order.
    own = (InboxNotification.recipient_id == p.id) & (InboxNotification.available_at <= utcnow())
    stmt = select(InboxNotification).where(own)
    if unread_only:
        stmt = stmt.where(InboxNotification.read_at.is_(None))
    if before_id is not None:
        cursor = db.scalar(select(InboxNotification).where(own, InboxNotification.id == before_id))
        if cursor is None:
            raise NotFound("알림 페이지를 찾을 수 없습니다. 새로고침해 주세요")
        stmt = stmt.where(or_(InboxNotification.available_at < cursor.available_at,
            and_(InboxNotification.available_at == cursor.available_at, InboxNotification.id < cursor.id)))
    rows = list(db.scalars(stmt.order_by(InboxNotification.available_at.desc(),
                                        InboxNotification.id.desc()).limit(limit + 1)))
    has_more = len(rows) > limit
    rows = rows[:limit]
    targets = booking_targets(db, rows)
    return {"items": [public_item(row, targets.get(row.id)) for row in rows],
            "unread": db.scalar(select(func.count()).select_from(InboxNotification)
                                .where(own, InboxNotification.read_at.is_(None))),
            "has_more": has_more, "next_before_id": rows[-1].id if has_more else None}


def unread_count(db, recipient_id):
    return db.scalar(select(func.count()).select_from(InboxNotification).where(
        InboxNotification.recipient_id == recipient_id,
        InboxNotification.available_at <= utcnow(), InboxNotification.read_at.is_(None)))


@router.put("/read-all")
def read_all(p: Principal = Depends(staff), db: Session = Depends(get_db)):
    now = utcnow()
    db.execute(update(InboxNotification).where(InboxNotification.recipient_id == p.id,
        InboxNotification.available_at <= now, InboxNotification.read_at.is_(None)).values(read_at=now))
    db.commit()
    return {"ok": True, "unread": unread_count(db, p.id)}


@router.put("/{notification_id}/read")
def read(notification_id: DbInt, p: Principal = Depends(staff), db: Session = Depends(get_db)):
    row = db.scalar(select(InboxNotification).where(InboxNotification.id == notification_id,
        InboxNotification.recipient_id == p.id, InboxNotification.available_at <= utcnow()).with_for_update())
    if row is None:
        raise NotFound("알림을 찾을 수 없습니다")
    if row.read_at is None:
        row.read_at = utcnow()
    db.commit()
    return {"ok": True, "unread": unread_count(db, p.id)}


@router.get("/{notification_id}/target")
def target(notification_id: DbInt, p: Principal = Depends(staff), db: Session = Depends(get_db)):
    """Resolve only an owned, arrived notification. No schema migration or inferred IDs."""
    from app.routers.bookings import _staff_out
    row = db.scalar(select(InboxNotification).where(
        InboxNotification.id == notification_id, InboxNotification.recipient_id == p.id,
        InboxNotification.available_at <= utcnow()))
    if row is None:
        raise NotFound("알림을 찾을 수 없습니다")
    resolved = booking_targets(db, [row]).get(row.id)
    result = {"notification": public_item(row, resolved), "type": row.kind}
    if row.kind in BOOKING_ACTIONS:
        result["type"] = "booking"
        result["booking"] = _staff_out(*resolved) if resolved else None
        result["unavailable"] = resolved is None
    return result
