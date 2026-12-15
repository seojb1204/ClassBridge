"""Staff push preferences and scheduled messages. Re-read the schedule immediately before sending."""
from collections import defaultdict
from datetime import datetime, time, timedelta

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.models import AppSetting, AuthSession, Booking, Notification, PushSubscription, Slot, User
from app.timeutil import kst_to_utc, to_kst

EMAIL_PAUSED = "booking_email_paused"


class Preferences(BaseModel):
    daily: bool
    at: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    reminder: bool
    instant: bool
    names: bool


def preferences(user):
    default = user.role == "professor"
    return Preferences(**({"daily": default, "at": "10:00", "reminder": False, "instant": default, "names": True}
                          | (user.alert_preferences or {})))


def email_paused(db):
    setting = db.get(AppSetting, EMAIL_PAUSED)
    return bool(setting and setting.value)


def devices(now):
    return select(PushSubscription, User).join(AuthSession, AuthSession.id == PushSubscription.session_id).join(
        User, User.id == AuthSession.user_id).where(AuthSession.expires_at > now, User.is_active.is_(True),
                                                   User.role.in_(("professor", "admin")))


def _scheduled():
    return (select(Slot.start_at).join(Booking, Booking.slot_id == Slot.id)
            .where(Booking.status == "booked", Slot.status == "open"))


def _today(now):
    day = to_kst(now).date()
    return _scheduled().where(Slot.end_at > now, Slot.start_at >= kst_to_utc(day, time.min),
                              Slot.start_at < kst_to_utc(day + timedelta(days=1), time.min))


def daily_due(pref, now):
    day = to_kst(now).date()
    return kst_to_utc(day, time.fromisoformat(pref.at)) if pref.daily and day.weekday() < 5 else None


GRACE = timedelta(minutes=3)


def enqueue_due(db, now):
    has_today = reminder_starts = None
    upcoming = now + timedelta(minutes=30)
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    targets = devices(now).with_only_columns(
        PushSubscription.id.label("device_id"), User.role, User.alert_preferences, User.email, maintain_column_froms=True)
    for target in db.execute(targets):
        pref = preferences(target)
        due = daily_due(pref, now)
        summary = due is not None and due <= now < due + GRACE
        if not summary and not pref.reminder:
            continue
        jobs = []
        if summary:
            if has_today is None:
                has_today = db.scalar(_today(now).limit(1)) is not None
            if has_today:
                jobs.append(("daily", due, to_kst(now).date().isoformat()))
        if pref.reminder:
            if reminder_starts is None:
                reminder_starts = db.scalars(_scheduled().where(
                    Slot.start_at > upcoming - GRACE, Slot.start_at <= upcoming).distinct()).all()
            for start in reminder_starts:
                when = start - timedelta(minutes=30)
                # A same-time daily summary covers today's bookings only.
                if when != due or to_kst(start).date() != to_kst(now).date():
                    jobs.append(("reminder", when, str(int(start.timestamp()))))
        for kind, when, key in jobs:
            stmt = insert(Notification).values(event_key=f"{kind}-{target.device_id}-{key}", chain_id=-int(when.timestamp()),
                booking_id=0, payload={"kind": kind, "due": when.isoformat()}, sender="", recipient=target.email,
                channel="push", subscription_id=target.device_id, next_attempt_at=now)
            db.execute(stmt.on_conflict_do_nothing(index_elements=[Notification.event_key]))
    db.commit()


def scheduled_message(db, payload, pref, now):
    when = datetime.fromisoformat(payload["due"])
    if not when <= now < when + GRACE:
        return None
    daily = payload["kind"] == "daily"
    upcoming = when + timedelta(minutes=30)
    if daily:
        if daily_due(pref, now) != when:
            return None
    elif not pref.reminder:
        return None
    # Only read identifying data immediately before delivery and only if enabled.
    stmt = _today(now) if daily else _scheduled().where(Slot.start_at == upcoming)
    if pref.names:
        stmt = stmt.outerjoin(User, User.id == Booking.student_id).add_columns(Booking.applicant_name, User.name)
    groups = defaultdict(list)
    for row in db.execute(stmt.order_by(Slot.start_at, Booking.id)):
        groups[row.start_at].append((row.applicant_name or row.name or "예약자") if pref.names else None)
    if not groups:
        return None
    day = to_kst(now)
    count = sum(map(len, groups.values()))
    weekday = "월화수목금토일"[day.weekday()]
    title = f"오늘 상담 {count}건 · {day.month}월 {day.day}일({weekday})" if daily else "30분 후 상담"
    lines = []
    for start, names in groups.items():
        k = to_kst(start)
        label = f"{'오전' if k.hour < 12 else '오후'} {k.hour % 12 or 12}시"
        if k.minute:
            label += f" {k.minute}분"
        people = ", ".join(names) if pref.names else f"{len(names)}명"
        lines.append(f"{label} · {people}" + (" · 30분 후" if daily and pref.reminder and start == upcoming else ""))
    body = "\n".join(lines)
    # Keep encrypted Web Push below the provider size limit; the full list opens in the app.
    if len(body.encode()) > 2400:
        body = body.encode()[:2300].decode(errors="ignore") + "… 앱에서 전체 일정 보기"
    url = "/#/bookings/today" if daily or to_kst(upcoming).date() == day.date() else "/#/bookings"
    return {"title": title, "body": body, "url": url}
