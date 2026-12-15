"""상담 시간·예약 저장소. 정원 증감은 조건부 UPDATE로 원자적으로 처리한다."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session, contains_eager, defer, load_only

from app.models import AuditLog, Booking, BookingEvent, Slot, User


def get_slot(db: Session, slot_id: int, lock: bool = False) -> Slot | None:
    stmt = select(Slot).where(Slot.id == slot_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return db.execute(stmt).scalar_one_or_none()


def list_slots(db: Session, start: datetime, end: datetime, include_cancelled: bool) -> list[Slot]:
    stmt = select(Slot).where(Slot.start_at >= start, Slot.start_at < end).order_by(Slot.start_at)
    if not include_cancelled:
        stmt = stmt.where(Slot.status == "open")
    return list(db.execute(stmt).scalars())


def overlapping_open_slots(db: Session, start: datetime, end: datetime, exclude_id: int | None = None) -> list[Slot]:
    stmt = select(Slot).where(Slot.status == "open", Slot.start_at < end, Slot.end_at > start)
    if exclude_id is not None:
        stmt = stmt.where(Slot.id != exclude_id)
    return list(db.execute(stmt).scalars())


def overlapping_blocks(db: Session, blocks: list[tuple[datetime, datetime]], *, lock: bool = False) -> list[Slot]:
    """One query for the sorted plan (max 300). Merge touching blocks, never breaks."""
    if not blocks:
        return []
    ranges = [blocks[0]]
    for start, end in blocks[1:]:
        if ranges[-1][1] == start:
            ranges[-1] = (ranges[-1][0], end)
        else:
            ranges.append((start, end))
    overlaps = or_(*(and_(Slot.start_at < end, Slot.end_at > start) for start, end in ranges))
    stmt = select(Slot).where(Slot.status == "open", overlaps).order_by(Slot.id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return list(db.scalars(stmt))


def has_active_bookings(db: Session, slot_ids: list[int]) -> bool:
    if not slot_ids:
        return False
    return db.scalar(select(Booking.id).where(
        Booking.slot_id.in_(slot_ids), Booking.status == "booked").limit(1)) is not None


def try_take_seat(db: Session, slot_id: int) -> bool:
    """정원이 남아 있을 때만 1석 차감. 동시 요청에서도 DB가 원자적으로 판단한다."""
    res = db.execute(
        update(Slot)
        .where(and_(Slot.id == slot_id, Slot.status == "open", Slot.booked_count < Slot.capacity))
        .values(booked_count=Slot.booked_count + 1)
        .execution_options(synchronize_session=False)
    )
    return res.rowcount == 1


def release_seat(db: Session, slot_id: int) -> None:
    db.execute(
        update(Slot).where(Slot.id == slot_id, Slot.booked_count > 0)
        .values(booked_count=Slot.booked_count - 1)
        .execution_options(synchronize_session=False)
    )


def get_booking(db: Session, booking_id: int, lock: bool = False) -> Booking | None:
    stmt = select(Booking).where(Booking.id == booking_id)
    if lock:
        stmt = stmt.with_for_update(of=Booking).execution_options(populate_existing=True)
    return db.execute(stmt).unique().scalar_one_or_none()


def active_booking_of(db: Session, student_id: int) -> Booking | None:
    return db.execute(
        select(Booking).options(defer(Booking.professor_note))
        .where(Booking.student_id == student_id, Booking.status == "booked")
    ).unique().scalar_one_or_none()


def bookings_of_student(db: Session, student_id: int, actions: tuple[str, ...]) -> list[tuple[Booking, int]]:
    # One snapshot of the booking and latest public event. The correlated lookup
    # uses booking_events.booking_id; it never loads event text or private notes.
    latest = select(func.max(BookingEvent.id)).where(
        BookingEvent.booking_id == Booking.id, BookingEvent.action.in_(actions),
        BookingEvent.actor_id != student_id).scalar_subquery()
    rows = db.execute(select(Booking, latest).options(defer(Booking.professor_note))
                      .where(Booking.student_id == student_id)
                      .order_by(Booking.created_at.desc(), Booking.id.desc()))
    return [(booking, event_id or 0) for booking, event_id in rows]


def active_bookings_for_slot(db: Session, slot_id: int) -> list[Booking]:
    return list(db.execute(
        select(Booking).where(Booking.slot_id == slot_id, Booking.status == "booked").with_for_update(of=Booking)
    ).unique().scalars())


def search_bookings(db: Session, start: datetime | None, end: datetime | None,
                    status: str | None, *, q: str = "", limit: int | None = None,
                    offset: int = 0) -> tuple[list[tuple[Booking, User | None]], int]:
    stmt = (select(Booking, User).outerjoin(User, User.id == Booking.student_id)
            .join(Slot, Slot.id == Booking.slot_id).options(contains_eager(Booking.slot),
                                                         load_only(User.id, User.name, User.email)))
    if start:
        stmt = stmt.where(Slot.start_at >= start)
    if end:
        stmt = stmt.where(Slot.start_at < end)
    if status:
        stmt = stmt.where(Booking.status == status)
    if query := q.strip().lower():
        # Never search notes or topics by accident. Include students who
        # booked with the professor without linking a Google account.
        stmt = stmt.where(or_(*(func.lower(col).contains(query, autoescape=True)
                                for col in (Booking.applicant_name, Booking.student_number, User.name, User.email))))
    stmt = stmt.order_by(Slot.start_at, Booking.id)
    if limit is None and not offset:
        rows = [(b, u) for b, u in db.execute(stmt)]
        return rows, len(rows)
    page = stmt.add_columns(func.count().over()).limit(limit).offset(offset)
    rows = db.execute(page).all()
    total = rows[0][2] if rows else 0
    if not rows and offset:
        ids = stmt.with_only_columns(Booking.id).order_by(None).subquery()
        total = db.scalar(select(func.count()).select_from(ids))
    return [(b, u) for b, u, _ in rows], total


def add_event(db: Session, booking_id: int, actor_id: int, action: str, detail: str = "") -> BookingEvent:
    event = BookingEvent(booking_id=booking_id, actor_id=actor_id, action=action, detail=detail[:500])
    db.add(event)
    db.flush()
    return event


def events_for(db: Session, booking_id: int) -> list[BookingEvent]:
    return list(db.execute(
        select(BookingEvent).where(BookingEvent.booking_id == booking_id).order_by(BookingEvent.at, BookingEvent.id)
    ).scalars())


def booked_slot_ids(db: Session, ids: list[int]) -> set[int]:
    """Any booking history, including cancelled/rescheduled bookings."""
    if not ids:
        return set()
    current = set(db.scalars(select(Booking.slot_id).where(Booking.slot_id.in_(ids)).distinct()))
    historical = db.scalars(select(AuditLog.target_id).where(
        AuditLog.action == "slot.booking_moved", AuditLog.target_type == "slot",
        AuditLog.target_id.in_([str(sid) for sid in ids])))
    return current | {int(sid) for sid in historical}
