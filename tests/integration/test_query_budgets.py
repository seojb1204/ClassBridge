"""Bound round trips, independent of the number of bookings or time blocks."""
from contextlib import contextmanager

from sqlalchemy import event

from tests.conftest import future_day, make_slots


@contextmanager
def selects(app):
    statements = []

    def collect(conn, cursor, statement, *_):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement.lower())

    event.listen(app.state.engine, "before_cursor_execute", collect)
    try:
        yield statements
    finally:
        event.remove(app.state.engine, "before_cursor_execute", collect)


def test_mine_loads_only_visible_update_ids_in_constant_queries(app, clients):
    prof, student, other = clients["prof"], clients["s1"], clients["s2"]
    slots = make_slots(prof, start="09:00", end="11:00", duration=10)
    for slot in slots[:-1]:
        bid = prof.post("/api/bookings", json={"slot_id": slot, "student_id": student.me["id"]}).json()["id"]
        assert student.post(f"/api/bookings/{bid}/cancel", json={}).status_code == 200
    b = student.post("/api/bookings", json={"slot_id": slots[-1]}).json()
    assert prof.put(f"/api/bookings/{b['id']}/note", json={"note": "private note"}).status_code == 200
    assert prof.post("/api/bookings", json={"slot_id": slots[0], "student_id": other.me["id"]}).status_code == 201
    with selects(app) as sql:
        r = student.get("/api/bookings/mine")
    rows = r.json()
    assert len(rows) == 12 and len(sql) <= 3
    assert all("professor_note" not in query and "booking_events.detail" not in query for query in sql)
    assert rows[0]["id"] == b["id"] and rows[0]["latest_update_id"] == 0
    assert not rows[0]["unread_update"] and all(row["unread_update"] for row in rows[1:])


def test_inbox_recipients_are_inserted_together(app, clients):
    from app.models import User
    from app.models.inbox import InboxNotification

    with app.state.SessionLocal.begin() as db:
        for i in range(20):
            db.add(User(google_sub=f"staff{i}", email=f"staff{i}@example.test", role="professor"))
    slot = make_slots(clients["prof"])[0]
    writes = []

    def collect(conn, cursor, statement, *_):
        if "INSERT INTO inbox_notifications" in statement:
            writes.append(statement)

    event.listen(app.state.engine, "before_cursor_execute", collect)
    try:
        response = clients["s1"].post("/api/bookings", json={"slot_id": slot})
        assert response.status_code == 201, response.text
    finally:
        event.remove(app.state.engine, "before_cursor_execute", collect)
    assert len(writes) == 1
    with app.state.SessionLocal() as db:
        assert db.query(InboxNotification).filter_by(kind="created").count() == 22


def test_weekly_plan_preview_create_replace_query_budgets(app, clients):
    staff = clients["prof"]
    spec = {"start_date": future_day().isoformat(), "start_time": "09:00", "end_time": "15:00",
            "repeat_weeks": 25, "duration_minutes": 25, "break_minutes": 5}
    with selects(app) as sql:
        created = staff.post("/api/slots", json=spec)
    assert created.status_code == 201 and created.json()["created"] == 300
    assert len(sql) <= 3
    with selects(app) as sql:
        preview = staff.post("/api/slots/preview", json=spec).json()
    assert preview["overlap_ids"] == created.json()["slot_ids"]
    assert len(sql) == 2
    with selects(app) as sql:
        r = staff.post("/api/slots/replace", json={**spec, "expected_overlap_ids": preview["overlap_ids"]})
    assert r.status_code == 200 and r.json()["replaced"] == 300
    assert len(sql) <= 4


def test_preview_does_not_replace_breaks_or_adjacent_slots(clients):
    staff = clients["prof"]
    before, first, pause, second, after = make_slots(staff, start="09:30", end="12:00")
    spec = {"start_date": future_day().isoformat(), "start_time": "10:00", "end_time": "11:30",
            "duration_minutes": 30, "break_minutes": 30}
    preview = staff.post("/api/slots/preview", json=spec).json()
    assert preview["overlap_ids"] == [first, second]
    result = staff.post("/api/slots/replace", json={**spec, "expected_overlap_ids": preview["overlap_ids"]})
    assert result.status_code == 200
    rows = clients["s1"].get(f"/api/slots?start={future_day()}&days=1").json()
    assert {r["id"] for r in rows} == {before, pause, after, *result.json()["slot_ids"]}
