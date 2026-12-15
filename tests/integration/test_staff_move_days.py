"""Staff slot choices use their existing policy, never the student's deadline or forward window."""
from datetime import timedelta

from app.models import Slot
from tests.conftest import future_day, make_slots
from tests.integration.test_query_budgets import selects


def test_staff_move_only_counts_open_future_times_and_omits_original(app, clients, monkeypatch):
    prof, admin, student = clients["prof"], clients["admin"], clients["s1"]
    day, other = future_day(2), future_day(70)
    earlier, near, original, full, withdrawn = make_slots(
        prof, day, start="09:00", end="11:30", duration=30, kind="group", capacity=2)
    far = make_slots(prof, other, start="14:00", end="15:00", duration=30)
    booking = student.post("/api/bookings", json={"slot_id": original}).json()
    for slot in (full, full, far[0]):
        assert prof.post("/api/bookings", json={"slot_id": slot, "applicant_name": "가상학생"}).status_code == 201
    assert prof.post(f"/api/slots/{withdrawn}/cancel", json={}).status_code == 200
    with app.state.SessionLocal() as db:
        now = db.get(Slot, near).start_at - timedelta(minutes=1)
        assert db.get(Slot, earlier).start_at < now
    monkeypatch.setattr("app.services.booking_service.utcnow", lambda: now)
    path = "/api/slots/available-days"
    url = f"{path}?staff_move_from={original}"
    assert student.get(url).status_code == 403
    assert clients["s2"].get(url).status_code == 403
    assert prof.get(path).json() == [{"date": str(day), "count": 1}]  # original is a group with 1 seat
    assert student.get(path).json() == [{"date": str(other), "count": 1}]  # 31 min to original, no move window
    expected = [{"date": str(day), "count": 1}, {"date": str(other), "count": 1}]
    for user in [prof, admin]:
        with selects(app) as sql:
            assert user.get(url).json() == expected
        assert len(sql) == 2  # session + time boundaries
        assert "slots.note" not in sql[-1] and "bookings." not in sql[-1]
    # No changes to booking rules. A staff move to the advertised time still goes through the write lock.
    result = prof.post(f"/api/bookings/{booking['id']}/reschedule", json={
        "new_slot_id": near, "expected_slot_id": original,
    })
    assert result.status_code == 200 and result.json()["slot"]["id"] == near
