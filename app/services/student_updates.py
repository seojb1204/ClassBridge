"""Owner-only projection. Never expose staff notes or general audit events."""
from sqlalchemy import and_, select, update

from app.core.errors import NotFound
from app.models import Booking, BookingEvent, Slot

ACTIONS = ("book_by_staff", "cancel_by_staff", "cancel_by_slot", "rescheduled", "slot_changed")


def detail(db, student_id, booking_id, *, include_current=False):
    # A single statement gives one snapshot even if a staff move commits during a read.
    # Keep an empty history distinct from a booking owned by another student.
    rows = db.execute(
        select(Booking.status, Slot.start_at, Slot.end_at, Slot.location,
               BookingEvent.id, BookingEvent.action, BookingEvent.detail, BookingEvent.at)
        .join(Slot, Slot.id == Booking.slot_id)
        .outerjoin(BookingEvent, and_(BookingEvent.booking_id == Booking.id,
                                     BookingEvent.action.in_(ACTIONS), BookingEvent.actor_id != student_id))
        .where(Booking.id == booking_id, Booking.student_id == student_id)
        .order_by(BookingEvent.id)
    ).all()
    if not rows:
        raise NotFound("예약을 찾을 수 없습니다")
    events = [{"id": e.id, "action": e.action, "detail": e.detail, "at": e.at} for e in rows if e.id is not None]
    if not include_current:
        return events
    row = rows[0]
    return {"status": row.status, "start_at": row.start_at, "end_at": row.end_at, "location": row.location,
            "events": events}


def mark_read(db, student_id, booking_id, event_id):
    owned = db.scalar(select(Booking.id).where(Booking.id == booking_id, Booking.student_id == student_id))
    if owned is None:
        raise NotFound("예약을 찾을 수 없습니다")
    # Acknowledge only the displayed event; later arrivals stay unread.
    visible = db.scalar(select(BookingEvent.id).where(
        BookingEvent.id == event_id, BookingEvent.booking_id == booking_id,
        BookingEvent.action.in_(ACTIONS), BookingEvent.actor_id != student_id))
    if visible is not None:
        db.execute(update(Booking).where(Booking.id == booking_id, Booking.student_id == student_id,
            Booking.student_seen_event_id < event_id).values(student_seen_event_id=event_id))
        db.commit()
