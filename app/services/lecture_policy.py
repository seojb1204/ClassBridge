"""Global single-professor calendar exclusion; shared transaction lock on PostgreSQL."""

from sqlalchemy import and_, or_, select, text

from app.core.errors import Conflict, Unauthorized
from app.models import Booking, Lecture, Slot, User
from app.services.calendar_policy import ensure_weekday
from app.timeutil import kst_date


def lock_calendar(db, *, shared=False):
    # Acquire before booking/slot row locks in every writer to avoid lock inversion.
    # Existing-slot reservations use row locks for their own booking and seats.
    # They can run together, but never alongside a lecture or calendar edit.
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock_shared(168482, 1)" if shared
                        else "SELECT pg_advisory_xact_lock(168482, 1)"))


def lock_lecture_write(db, actor_id):
    lock_calendar(db)
    staff = select(User.id).where(User.id == actor_id, User.role.in_(("professor", "admin")),
                                  User.is_active.is_(True)).with_for_update(read=True)
    if db.scalar(staff) is None:
        raise Unauthorized("계정 상태가 변경되었습니다. 다시 로그인하세요.")


def lecture_overlap(db, start, end, exclude_id=None):
    query = select(Lecture.id).where(Lecture.status == "active", Lecture.start_at < end, Lecture.end_at > start)
    if exclude_id is not None:
        query = query.where(Lecture.id != exclude_id)
    return db.scalar(query.limit(1)) is not None


def ensure_lectures_allowed(db, blocks, exclude_id=None):
    """All weeks must pass before anything is written. Gaps are not conflicts."""
    for start, end in blocks:
        ensure_weekday(start, end)

    def overlaps(model):
        return or_(*(and_(model.start_at < end, model.end_at > start) for start, end in blocks))

    busy = select(Lecture.start_at).where(Lecture.status == "active", overlaps(Lecture))
    if exclude_id is not None:
        busy = busy.where(Lecture.id != exclude_id)
    lecture = db.scalar(busy.order_by(Lecture.start_at).limit(1))
    booked = (select(Slot.start_at).join(Booking, Booking.slot_id == Slot.id)
              .where(Booking.status == "booked", overlaps(Slot)).order_by(Slot.start_at).limit(1))
    booking = db.scalar(booked)
    if lecture is not None and (booking is None or lecture <= booking):
        raise Conflict(f"{kst_date(lecture)}에 이미 등록된 강의와 시간이 겹칩니다", code="lecture_overlap")
    if booking is not None:
        raise Conflict(f"{kst_date(booking)} 기존 상담 예약과 겹쳐 강의를 저장할 수 없습니다. 기존 예약은 유지됩니다.",
                       code="lecture_booking_overlap")
