from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import AuditLog, Blackout, Booking, Slot
from tests.conftest import future_day, make_slots


def plan(day, skip):
    return {"start_date": str(day), "start_time": "13:00", "end_time": "14:00", "repeat_weeks": 3,
            "duration_minutes": 20, "excluded_dates": [str(value) for value in skip]}


def test_skip_booked_week_preserves_all_existing_data_and_default_break(app, clients):
    prof, student = clients["prof"], clients["s1"]
    first = future_day(7)
    skipped = first + timedelta(weeks=1)
    original = make_slots(prof, day=skipped, start="13:00", end="14:00", duration=60)[0]
    bid = student.post("/api/bookings", json={"slot_id": original}).json()["id"]
    assert clients["admin"].put("/api/admin/settings", json={"default_break_minutes": 10}).is_success
    assert "default_break_minutes" not in student.get("/api/booking-policy").json()
    assert prof.get("/api/booking-policy").json()["default_break_minutes"] == 10
    full = prof.post("/api/slots/preview", json=plan(first, [])).json()
    assert full["protected_ids"] == [original] and full["created"] == 6
    spec = plan(first, [skipped])
    preview = prof.post("/api/slots/preview", json=spec).json()
    assert preview["excluded_dates"] == [str(skipped)] and preview["created"] == 4
    assert preview["overlap_ids"] == [] and preview["skipped_blackout_days"] == []
    saved = prof.post("/api/slots", json={**spec, "expected_plan_revision": preview["plan_revision"]})
    assert saved.status_code == 201 and saved.json()["created"] == 4
    with app.state.SessionLocal() as db:
        assert db.get(Booking, bid).status == "booked"
        assert db.get(Slot, original).booked_count == 1
        assert db.scalar(select(Blackout)) is None
        audit = db.scalars(select(AuditLog).where(AuditLog.action == "slot.create").order_by(AuditLog.id.desc())).first()
        assert audit.detail["excluded_dates"] == [str(skipped)]
    # Omission has no effect on other openings on the same day.
    assert len(make_slots(prof, day=skipped, start="15:00", end="15:20", duration=20)) == 1


def test_excluded_lecture_dates_do_not_shift_or_extend_the_series(clients):
    prof = clients["prof"]
    day = future_day(6)
    second = day + timedelta(weeks=1)
    body = {"title": "가상 강의", "date": str(day), "weeks": 3, "start_time": "10:00", "end_time": "11:00"}
    r = prof.post("/api/lectures", json={**body, "excluded_dates": [str(day), str(second)]})
    assert r.status_code == 201 and len(r.json()) == 1
    assert r.json()[0]["start_at"].startswith(str(day + timedelta(weeks=2)))
    assert prof.post("/api/lectures", json={**body, "excluded_dates": [str(day + timedelta(weeks=4))]}).status_code == 400


@pytest.mark.parametrize("failure", ["outside", "all", "time_zone", "overflow"])
def test_bad_plan_rejected_in_preview_registration_and_replacement(clients, failure):
    staff = clients["prof"]
    day = future_day(2)
    spec = plan(day, [])
    if failure == "outside":
        spec["excluded_dates"] = [str(day + timedelta(days=1))]
    if failure == "all":
        spec["excluded_dates"] = [str(day + timedelta(weeks=i)) for i in range(3)]
    if failure == "time_zone":
        spec["start_time"] = "10:00:00+09:00"
    if failure == "overflow":
        spec["start_date"] = "9999-12-30"
    for path in ("/api/slots/preview", "/api/slots", "/api/slots/replace"):
        r = staff.post(path, json=spec)
        assert r.status_code == 400, r.text
    assert staff.get(f"/api/slots?start={day}&days=28").json() == []


@pytest.mark.parametrize("day", ["0001-01-01", "9999-12-31"])
def test_calendar_bounds_are_validation_errors(clients, day):
    for path in ("/api/slots", "/api/lectures", "/api/lectures/calendar", "/api/bookings"):
        r = clients["prof"].get(f"{path}?start={day}&days=7")
        assert r.status_code == 400, (path, r.text)


def test_changed_defaults_do_not_silently_change_the_preview(clients):
    staff = clients["prof"]
    spec = plan(future_day(), [])
    preview = staff.post("/api/slots/preview", json=spec).json()
    assert clients["admin"].put("/api/admin/settings", json={"default_break_minutes": 10}).is_success
    r = staff.post("/api/slots", json={**spec, "expected_plan_revision": preview["plan_revision"]})
    assert r.status_code == 409 and r.json()["error"] == "slot_preview_stale"
