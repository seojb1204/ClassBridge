from datetime import timedelta

from tests.conftest import future_day, make_slots
from tests.integration.test_query_budgets import selects
from tests.test_lectures import body


def test_26_weeks_are_checked_in_bulk_with_a_precise_conflicting_date(app, clients):
    prof, student = clients["prof"], clients["s1"]
    date = future_day() + timedelta(weeks=25)
    slot = make_slots(prof, day=date)[0]
    assert prof.post("/api/bookings", json={"slot_id": slot, "student_id": student.me["id"]}).is_success
    with selects(app) as sql:
        result = prof.post("/api/lectures", json=body(weeks=26))
    assert result.status_code == 409 and result.json()["error"] == "lecture_booking_overlap"
    assert date.isoformat() in result.json()["message"] and len(sql) <= 4
    assert prof.get(f"/api/lectures?start={future_day()}&days=90").json() == []
    with selects(app) as sql:
        result = prof.post("/api/lectures", json=body(weeks=26, excluded_dates=[str(date)]))
    assert result.status_code == 201 and len(result.json()) == 25 and len(sql) <= 4
    assert student.get("/api/bookings/mine").json()[0]["slot"]["id"] == slot


def test_cancellation_requires_the_exact_reviewed_occurrences(clients):
    prof, admin = clients["prof"], clients["admin"]
    rows = prof.post("/api/lectures", json=body(weeks=3)).json()
    first, second, last = (f"/api/lectures/{row['id']}" for row in rows)
    preview = first + "/series"
    assert clients["s1"].get(preview).status_code == 403
    assert [x["revision"] for x in prof.get(preview).json()] == [x["revision"] for x in rows]
    changes = {**body(), "title": "다른 관리자의 강의", "date": rows[1]["start_at"][:10],
               "expected_revision": rows[1]["revision"]}
    assert admin.patch(second, json=changes).is_success
    assert prof.patch(second, json={**changes, "title": "덮어쓰기"}).status_code == 409
    cancel = first + "/cancel?series=true"
    stale = {"expected_revisions": [x["revision"] for x in rows]}
    result = prof.post(cancel, json=stale)
    assert result.status_code == 409 and result.json()["error"] == "lecture_changed"
    assert admin.post(last + "/cancel").json() == {"cancelled": 1}
    assert admin.post(last + "/cancel").json() == {"cancelled": 0}
    current = prof.get(preview).json()
    assert len(current) == 2 and current[1]["title"] == "다른 관리자의 강의"
    assert prof.post(cancel, json=stale).status_code == 409
    assert prof.post(cancel, json={"expected_revisions": [x["revision"] for x in current]}).json() == {"cancelled": 2}
    assert prof.get(f"/api/lectures?start={future_day()}&days=30").json() == []
    logs = admin.get("/api/admin/audit?action=lecture.cancel").json()
    assert [x["detail"]["count"] for x in logs] == [2, 1]
