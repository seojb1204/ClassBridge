"""Guard concurrent admin work and paginate without the student directory."""
import pytest
from sqlalchemy import event

from app.core.errors import Conflict
from app.db import utcnow
from app.models import AuditLog, User
from app.services import settings_service, user_service
from tests.conftest import login


def test_account_directory_only_returns_a_bounded_page_of_matching_users(app, clients):
    path = "/api/admin/users/search"
    for role in ("s1", "prof"):
        assert clients[role].post(path, json={}).status_code == 403
    admin = clients["admin"]
    with app.state.SessionLocal.begin() as db:
        db.add_all(User(name=f"학생 {i:03}", email=f"student_{i:03}@example.test", google_sub=f"dummy{i}")
                   for i in range(107))
    filters = {"role": "student", "q": "STUDENT_"}
    page = admin.post(path, json=filters).json()
    assert page["total"] == 107 and len(page["items"]) == 50
    assert all("google_sub" not in user and "alert_preferences" not in user for user in page["items"])
    last = admin.post(path, json={**filters, "offset": 100}).json()
    assert last["items"][0]["name"] == "학생 100" and len(last["items"]) == 7
    assert admin.post(path, json={**filters, "q": "%"}).json()["total"] == 0
    assert admin.post(path, json={**filters, "role": "professor"}).json()["total"] == 0
    assert admin.post(path, json={"limit": 101}).status_code == 422


def test_account_changes_compare_both_fields_and_invalidate_sessions(clients):
    admin, student = clients["admin"], clients["s1"]
    target = f"/api/admin/users/{student.me['id']}"
    prior = {"expected_role": "student", "expected_active": True}
    assert admin.put(target + "/active", json={**prior, "is_active": False}).status_code == 200
    result = admin.put(target + "/role", json={**prior, "role": "professor"})
    assert result.status_code == 409 and result.json()["error"] == "user_changed"
    assert student.get("/api/me").status_code == 401
    assert admin.put(target + "/role", json={**prior, "expected_active": False, "role": "admin"}).is_success
    result = admin.put(target + "/active", json={**prior, "expected_active": False, "is_active": True})
    assert result.status_code == 409 and result.json()["error"] == "user_changed"
    assert len(admin.get("/api/admin/audit?action=user.role_change").json()) == 1


def test_revoked_admin_cannot_finish_from_a_stale_loaded_object(app, clients):
    admin, target = clients["admin"], clients["s1"].me["id"]
    second_id = login(app, "operator@test.ac.kr").me["id"]
    path = f"/api/admin/users/{second_id}/role"
    assert admin.put(path, json={"role": "admin"}).is_success
    with app.state.SessionLocal() as pending:
        old = pending.get(User, second_id)
        assert old.role == "admin"
        assert admin.put(path, json={"role": "student"}).is_success
        with pytest.raises(Conflict, match="관리자 권한"):
            user_service.set_active(pending, old, target, False)
        pending.rollback()
        with pytest.raises(Conflict, match="관리자 권한"):
            settings_service.update_settings(pending, second_id, {"booking_window_days": 99})
    assert clients["s1"].get("/api/me").is_success
    assert admin.get("/api/admin/settings").json()["values"]["booking_window_days"] == 30


def test_settings_stale_value_fails_as_a_unit_and_unrelated_changes_work(clients):
    admin = clients["admin"]
    path = "/api/admin/settings"
    before = admin.get(path).json()["values"]
    assert admin.put(path, json={"booking_window_days": 20, "expected_values": before}).is_success
    result = admin.put(path, json={"default_break_minutes": 10, "booking_window_days": 21, "expected_values": before})
    assert result.status_code == 409 and result.json()["error"] == "settings_changed"
    assert admin.get(path).json()["values"] == {**before, "booking_window_days": 20}
    assert admin.put(path, json={"default_break_minutes": 10, "expected_values": before}).is_success
    assert admin.put(path, json={"default_break_minutes": 10}).is_success
    for invalid in ("", {"default_break_minutes": True}, {"unknown": 0}):
        assert admin.put(path, json={"expected_values": invalid, "default_break_minutes": 9}).status_code == 400
    assert len(admin.get("/api/admin/audit?action=settings.update").json()) == 2


def test_audit_handles_equal_timestamps_new_inserts_and_one_query_per_page(app, clients):
    admin = clients["admin"]
    at = utcnow()
    with app.state.SessionLocal.begin() as db:
        db.add_all(AuditLog(at=at, actor_id=admin.me["id"], action="slot.create",
                            target_id=str(i)) for i in range(205))
    path = "/api/admin/audit?action=slot.create&limit=100"
    rows = admin.get(path).json()
    assert rows[0]["actor_name"] == (admin.me["name"] or admin.me["email"])
    assert not {"google_sub", "alert_preferences", "email"} & rows[0].keys()
    with app.state.SessionLocal.begin() as db:
        db.add(AuditLog(action="slot.create", target_id="new"))
    queries = []

    def count_query(conn, cursor, statement, params, context, many):
        if "FROM audit_logs" in statement:
            queries.append(statement)
    event.listen(app.state.engine, "before_cursor_execute", count_query)
    try:
        for _ in range(2):
            rows.extend(admin.get(path + f"&before_id={rows[-1]['id']}").json())
    finally:
        event.remove(app.state.engine, "before_cursor_execute", count_query)
    assert len(queries) == 2
    assert [row["target_id"] for row in rows] == [str(i) for i in reversed(range(205))]
    assert admin.get(path + "&before_id=2147483647").json() == []
    assert admin.get(path + "&offset=1").json() == rows[:100]
