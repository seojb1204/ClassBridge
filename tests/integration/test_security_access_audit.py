from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.core.rate_limit import RateLimiter
from app.db import utcnow
from app.models import AuditLog, Survey
from app.repositories import audit
from app.services.access_audit import AuditUnavailable, record
from app.services.retention import overdue
from tests.conftest import login, make_slots


def logs(app, action):
    with app.state.SessionLocal() as db:
        return list(db.scalars(select(AuditLog).where(AuditLog.action == action)))


@pytest.fixture
def security_accounts(app):
    app.state.settings.professor_emails.append("second-prof@test.ac.kr")
    return {name: login(app, email) for name, email in {
        "admin": "admin@test.ac.kr", "p1": "prof@test.ac.kr",
        "p2": "second-prof@test.ac.kr", "a": "a@test.ac.kr", "b": "b@test.ac.kr",
    }.items()}


def test_notes_and_all_export_formats_audited_without_content(app, security_accounts):
    p, a = security_accounts["p1"], security_accounts["a"]
    slot = make_slots(p)[0]
    booking = a.post("/api/bookings", json={"slot_id": slot, "topic": "PRIVATE_TOPIC"}).json()
    assert p.put(f"/api/bookings/{booking['id']}/note", json={"note": "PRIVATE_NOTE"}).status_code == 200
    assert p.get("/api/bookings").status_code == 200
    assert p.get("/api/staff/notes", params={"q": "PRIVATE_NOTE"}).status_code == 200
    assert p.post("/api/staff/notes/search", json={"q": "PRIVATE_NOTE"}).status_code == 200
    assert p.post("/api/bookings/search", json={"q": "a@test.ac.kr"}).status_code == 200
    today = utcnow().date()
    for fmt in ("xlsx", "csv", "print"):
        response = p.get("/api/exports/consultations", params={
            "start": str(today), "end": str(today + timedelta(days=10)),
            "format": fmt, "include_notes": "true", "include_contacts": "true"})
        assert response.status_code == 200
    reads = logs(app, "consultation.read")
    exports = logs(app, "consultation.export")
    assert len(reads) == 4 and len(exports) == 3
    assert all(str(booking["id"]) in row.detail["record_ids"] for row in reads + exports)
    assert {row.detail["format"] for row in exports} == {"xlsx", "csv", "print"}
    assert all(row.actor_id == p.me["id"] for row in reads + exports)
    assert all("PRIVATE" not in str(row.detail) and "@" not in str(row.detail) for row in reads + exports)
    assert a.get("/api/staff/notes").status_code == 403
    assert len(logs(app, "consultation.read")) == 4


def test_audit_failure_blocks_export_and_does_not_commit_unrelated_changes(app, security_accounts, monkeypatch):
    p = security_accounts["p1"]
    def fail(*args, **kwargs):
        raise OperationalError("SECRET_SQL", {}, Exception("SECRET_ERROR"))
    monkeypatch.setattr(audit, "add", fail)
    response = p.get("/api/exports/consultations", params={"start": "2026-12-01", "end": "2026-12-02"})
    assert response.status_code == 503
    assert response.json()["error"] == "audit_unavailable"
    assert "SECRET" not in response.text
    with app.state.SessionLocal() as db:
        db.add(Survey(title="pending", created_by_id=p.me["id"]))
        with pytest.raises(AuditUnavailable):
            record(db, p.me["id"], "test.read", "survey")
        db.rollback()


def test_missing_close_date_is_reported_without_guessing_or_deleting(app, security_accounts):
    p = security_accounts["p1"]
    with app.state.SessionLocal() as db:
        survey = Survey(title="undated", status="closed", created_by_id=p.me["id"])
        db.add(survey)
        db.commit()
        sid = survey.id
        result = overdue(db, utcnow())
        assert result["surveys_missing_close_date"]["ids"] == [sid]
        assert db.get(Survey, sid) is not None


def test_google_limit_counts_invalid_callbacks_without_contacting_google(app):
    app.state.auth_limiter = RateLimiter([(2, 60)])
    client = TestClient(app)
    assert client.get("/auth/google/callback").status_code == 401
    assert client.get("/auth/google/callback").status_code == 401
    response = client.get("/auth/google/callback")
    assert response.status_code == 429
    assert not logs(app, "consultation.read")


def test_survey_results_and_export_audited_but_submission_not_identified(app, security_accounts):
    p, a = security_accounts["p1"], security_accounts["a"]
    survey = p.post("/api/surveys", json={"title": "synthetic", "min_results": 1,
        "questions": [{"qtype": "short", "title": "example"}]}).json()
    sid = survey["id"]
    assert p.post(f"/api/surveys/{sid}/publish").status_code == 200
    assert a.post(f"/api/surveys/{sid}/responses", json={
        "answers": {str(survey["questions"][0]["id"]): "PRIVATE_ANSWER"}}).status_code == 201
    assert p.get(f"/api/surveys/{sid}/results").status_code == 200
    assert p.get(f"/api/surveys/{sid}/export.xlsx").status_code == 200
    for action in ("survey.results.read", "survey.export"):
        row, = logs(app, action)
        assert row.actor_id == p.me["id"] and row.target_id == str(sid)
        assert "PRIVATE" not in str(row.detail)
    assert security_accounts["admin"].get("/api/admin/audit").status_code == 200
    assert len(logs(app, "audit.read")) == 1
