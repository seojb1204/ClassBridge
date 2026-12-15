"""What was on screen must still be true when a write takes the calendar lock."""
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import Booking, Slot
from tests.conftest import future_day, make_slots


def slots_for(client):
    return client.get(f"/api/slots?start={future_day()}&days=1").json()


@pytest.mark.parametrize("role", ["s1", "prof", "admin"])
def test_cancel_does_not_follow_a_moved_booking(app, clients, role):
    prof, student = clients["prof"], clients["s1"]
    old, new = make_slots(prof)
    bid = student.post("/api/bookings", json={"slot_id": old}).json()["id"]
    assert prof.post(f"/api/bookings/{bid}/reschedule", json={"new_slot_id": new}).status_code == 200
    response = clients[role].post(f"/api/bookings/{bid}/cancel",
                                  json={"expected_slot_id": old, "reason": "이전 시간 취소"})
    assert response.status_code == 409 and response.json()["error"] == "booking_changed"
    with app.state.SessionLocal() as db:
        assert db.get(Booking, bid).status == "booked" and db.get(Booking, bid).slot_id == new
        assert [db.get(Slot, sid).booked_count for sid in (old, new)] == [0, 1]


def test_cutoff_status_and_calendar_use_the_original_appointment(app, clients, monkeypatch):
    staff, student = clients["prof"], clients["s1"]
    original, later = make_slots(staff)
    booked = student.post("/api/bookings", json={"slot_id": original}).json()
    path = f"/api/bookings/{booked['id']}"
    with app.state.SessionLocal() as db:
        deadline = db.get(Slot, original).start_at - timedelta(minutes=30)
    monkeypatch.setattr("app.services.booking_service.utcnow", lambda: deadline)
    on_time = student.get("/api/bookings/mine").json()[0]
    assert on_time["can_change"] and datetime.fromisoformat(on_time["change_deadline"]) == deadline
    assert slots_for(student)[1]["bookable"]
    assert student.get("/api/slots/available-days").json() == [{"date": future_day().isoformat(), "count": 1}]
    monkeypatch.setattr("app.services.booking_service.utcnow", lambda: deadline + timedelta(microseconds=1))
    assert not student.get("/api/bookings/mine").json()[0]["can_change"]
    assert not slots_for(student)[1]["bookable"]
    assert "변경 마감" in slots_for(student)[1]["reason"]
    assert student.get("/api/slots/available-days").json() == []
    assert student.post(path + "/cancel", json={}).json()["error"] == "cancel_deadline"
    assert student.post(path + "/reschedule", json={"new_slot_id": later}).json()["error"] == "cancel_deadline"
    assert staff.post(path + "/reschedule", json={"new_slot_id": later}).status_code == 200


def test_stale_slot_and_plan_cannot_override_reviewed_times(clients):
    staff, student = clients["prof"], clients["s1"]
    first, second = make_slots(staff)
    spec = dict(start_date=str(future_day()), start_time="10:00", end_time="11:00", duration_minutes=60)
    preview = staff.post("/api/slots/preview", json=spec).json()
    rev = slots_for(student)[1]["revision"]
    assert staff.patch(f"/api/slots/{second}", json={"location": "새 강의실", "expected_revision": rev}).is_success
    r = staff.patch(f"/api/slots/{second}", json={"location": "이전 강의실", "expected_revision": rev})
    assert r.status_code == 409 and r.json()["error"] == "slot_changed"
    r = staff.post(f"/api/slots/{second}/cancel", json={"expected_revision": rev})
    assert r.status_code == 409 and r.json()["error"] == "slot_changed"
    r = staff.post("/api/slots/replace", json={**spec, "expected_overlap_ids": preview["overlap_ids"],
                                             "expected_plan_revision": preview["plan_revision"]})
    assert r.status_code == 409 and r.json()["error"] == "slot_preview_stale"
    r = student.post("/api/bookings", json={"slot_id": second, "expected_slot_revision": rev})
    assert r.status_code == 409 and r.json()["error"] == "slot_changed"
    bid = student.post("/api/bookings", json={"slot_id": first}).json()["id"]
    r = student.post(f"/api/bookings/{bid}/reschedule", json={"new_slot_id": second,
                                                             "expected_new_slot_revision": rev})
    assert r.status_code == 409 and r.json()["error"] == "slot_changed"
    assert student.get("/api/bookings/mine").json()[0]["slot"]["id"] == first
    assert slots_for(student)[1]["location"] == "새 강의실"


@pytest.mark.parametrize("replace", [False, True])
@pytest.mark.parametrize("changed", [
    {"capacity": 3}, {"location": "다른 장소"}, {"note": "미리 보지 않은 안내"}, {"kind": "individual", "capacity": 1},
])
def test_preview_binds_the_public_details_for_all_created_slots(clients, replace, changed):
    staff = clients["prof"]
    if replace:
        make_slots(staff)
    spec = dict(start_date=str(future_day()), start_time="10:00", end_time="11:00", duration_minutes=30,
                kind="group", capacity=2, location="자료실", note="상담 전 준비 사항")
    preview = staff.post("/api/slots/preview", json=spec).json()
    path = "/api/slots/replace" if replace else "/api/slots"
    confirmed = {**spec, "expected_plan_revision": preview["plan_revision"]}
    if replace:
        confirmed["expected_overlap_ids"] = preview["overlap_ids"]
    before = slots_for(staff)
    r = staff.post(path, json={**confirmed, **changed})
    assert r.status_code == 409 and r.json()["error"] == "slot_preview_stale"
    assert before == slots_for(staff)
    assert staff.post(path, json=confirmed).is_success
    rows = slots_for(clients["s1"])
    assert len(rows) == 2 and all(row["note"] == spec["note"] and row["capacity"] == 2 for row in rows)


def test_force_cancel_checks_actual_people_even_when_the_count_matches(clients):
    staff, first, second = clients["prof"], clients["s1"], clients["s2"]
    slot = make_slots(staff, kind="group", capacity=2)[0]
    rev = slots_for(first)[0]["revision"]
    payload = {"slot_id": slot, "expected_slot_revision": rev}
    old = first.post("/api/bookings", json=payload).json()["id"]
    current = second.post("/api/bookings", json=payload).json()["id"]
    assert first.post(f"/api/bookings/{old}/cancel", json={}).is_success
    newer = clients["s3"].post("/api/bookings", json=payload).json()["id"]
    body = {"force": True, "reason": "수업 일정 변경", "expected_revision": rev}
    r = staff.post(f"/api/slots/{slot}/cancel", json={**body, "expected_booking_ids": [old, current]})
    assert r.status_code == 409 and r.json()["error"] == "slot_bookings_changed"
    assert slots_for(staff)[0]["remaining"] == 0
    r = staff.post(f"/api/slots/{slot}/cancel", json={**body, "expected_booking_ids": [newer, current]})
    assert r.json() == {"cancelled_bookings": 2}


def test_conflicting_notes_and_outcomes_are_not_overwritten(app, clients, monkeypatch):
    staff, student = clients["prof"], clients["s1"]
    slot = make_slots(staff)[0]
    bid = student.post("/api/bookings", json={"slot_id": slot}).json()["id"]
    base = f"/api/bookings/{bid}"
    revision = staff.get("/api/bookings").json()[0]["note_revision"]
    a = staff.put(base + "/note", json={"note": "먼저 저장", "expected_note_revision": revision}).json()
    assert a["note_revision"] != revision
    assert staff.get("/api/staff/notes").json()["items"][0]["note_revision"] == a["note_revision"]
    b = clients["admin"].put(base + "/note", json={"note": "동시 작성", "expected_note_revision": revision})
    assert b.status_code == 409 and b.json()["error"] == "note_changed"
    assert staff.get("/api/bookings").json()[0]["professor_note"] == "먼저 저장"
    assert staff.get(base + "/note").json() == {"note": "먼저 저장", "note_revision": a["note_revision"]}
    for key in ("s1", "s2"):
        assert clients[key].get(base + "/note").status_code == 403
    assert "note_revision" not in student.get("/api/bookings/mine").text
    with app.state.SessionLocal() as db:
        after_start = db.scalar(select(Slot.start_at).where(Slot.id == slot)) + timedelta(minutes=1)
    monkeypatch.setattr("app.services.booking_service.utcnow", lambda: after_start)
    assert staff.post(base + "/outcome", json={"outcome": "completed", "expected_status": "booked"}).is_success
    r = staff.post(base + "/outcome", json={"outcome": "no_show", "expected_status": "booked"})
    assert r.status_code == 409 and r.json()["error"] == "booking_changed"
    assert staff.post(base + "/outcome", json={"outcome": "no_show", "expected_status": "completed"}).is_success


@pytest.mark.parametrize(("start", "end"), [
    ("09:30:00", None), ("12:00:00+09:00", "12:01:00+09:00"), ("10:00:00+09:00", "14:01:00+09:00"),
])
def test_invalid_edit_keeps_original_time(clients, start, end):
    staff = clients["prof"]
    sid = make_slots(staff)[0]
    data = {"start_at": f"{future_day()}T{start}"}
    if end:
        data["end_at"] = f"{future_day()}T{end}"
    before = slots_for(staff)[0]
    assert staff.patch(f"/api/slots/{sid}", json=data).status_code == 400
    assert slots_for(staff)[0] == before
