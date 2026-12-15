"""PostgreSQL worker planning. Only fixtures, no transport or external endpoint."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import AuthSession, Notification, PushSubscription, Slot, User
from app.services.notifications import next_worker_delay
from app.services.personal_alerts import enqueue_due, preferences, scheduled_message
from app.timeutil import KST
from tests.conftest import PG_URL, PROF, login, make_slots
from tests.integration.test_push import enable, subscription
from tests.postgres.test_pg import pg_app  # noqa: F401

pytestmark = pytest.mark.skipif(not PG_URL, reason="TEST_PG_URL 미설정")


def test_midnight_reminder_uses_earliest_slot_and_deduplicates_parallel_scans(pg_app):  # noqa: F811
    app = pg_app
    settings = enable(app)
    prof = login(app, PROF)
    assert prof.post("/api/admin/push-subscription", json=subscription()).status_code == 200
    now = datetime(2026, 1, 4, 23, 35, tzinfo=KST)  # Sunday evening, next appointment is Monday.
    slots = make_slots(prof)
    for i, sid in enumerate(slots):
        student = login(app, f"pg-{i}@example.test")
        assert student.post("/api/bookings", json={"slot_id": sid}).status_code == 201
    factory = app.state.SessionLocal
    with factory.begin() as db:
        sub = db.scalar(select(PushSubscription))
        db.get(AuthSession, sub.session_id).expires_at = now + timedelta(days=1)
        db.get(User, prof.me["id"]).alert_preferences = {"daily": False, "reminder": True, "names": False}
        for sid, mins in zip(slots, (35, 65), strict=True):
            slot = db.get(Slot, sid)
            slot.start_at, slot.end_at = now + timedelta(minutes=mins), now + timedelta(minutes=mins + 15)
        for msg in db.scalars(select(Notification)):
            msg.status = "sent"
    assert next_worker_delay(factory, settings, now) == 300
    due = now + timedelta(minutes=5)

    def run(_):
        with factory() as db:
            enqueue_due(db, due)

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(run, range(2)))
    with factory() as db:
        jobs = db.scalars(select(Notification).where(Notification.status == "pending")).all()
        assert len(jobs) == 1 and jobs[0].subscription_id == sub.id
        pref = preferences(db.get(User, prof.me["id"]))
        assert scheduled_message(db, jobs[0].payload, pref, due) == {
            "title": "30분 후 상담", "body": "오전 12시 10분 · 1명", "url": "/#/bookings",
        }
