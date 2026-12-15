"""Malformed fields must be recoverable without echoing private input or writing partial rows."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DataError, SQLAlchemyError

from app.config import Settings
from app.models import Suggestion, Survey

MARKER = "개인상담내용"


def assert_portable_errors(app, prof):
    with TestClient(app, raise_server_exceptions=False, cookies=prof.cookies,
                    headers={"X-CSRF-Token": prof.me["csrf_token"]}) as c:
        with app.state.SessionLocal() as db:
            surveys = db.scalar(select(func.count()).select_from(Survey))
        for title, when in ((MARKER + "\x00학생", None), (MARKER, "0001-01-01T00:00:00+09:00"),
                            (MARKER, "9999-12-31T23:00:00Z")):
            r = c.post("/api/surveys", json={"title": title, "opens_at": when})
            assert r.status_code == 422, r.text
            assert MARKER not in r.text
        assert c.get("/api/students", params={"q": MARKER + "\x00"}).status_code == 422
        assert c.get("/api/surveys/" + str(10**30)).status_code == 422
        assert c.get("/api/suggestions", params={"offset": 10**30}).status_code == 422
        assert c.post("/api/bookings", json={"slot_id": str(10**30), "applicant_name": MARKER}).status_code == 422
        with app.state.SessionLocal() as db:
            assert db.scalar(select(func.count()).select_from(Survey)) == surveys
        assert c.get("/api/me").status_code == 200


def test_sqlite_and_kst_input_limits(app, clients):
    assert_portable_errors(app, clients["prof"])


def test_unsupported_characters_never_become_partial_submissions(app, clients):
    p = clients["s1"]
    data = {"category": "other", "content": "한글\x00다음 줄"}
    r = p.post("/api/suggestions", json=data)
    assert r.status_code == 422
    assert r.json()["fields"] == ["content"]
    assert p.post("/api/suggestions", json={**data, "content": "한글\n😀 다음 줄"}).status_code == 201
    with app.state.SessionLocal() as db:
        assert db.scalars(select(Suggestion.content)).all() == ["한글\n😀 다음 줄"]


def test_validation_does_not_echo_untrusted_keys_or_nested_answers(clients):
    result = clients["s1"].post("/api/surveys/1/responses", json={"answers": {MARKER: {"잘못된 값": 1}}})
    assert result.status_code == 422
    assert MARKER not in result.text
    assert result.json()["fields"] == ["answers"]
    result = clients["prof"].put("/api/announcement", json={MARKER: 1})
    assert result.status_code == 422 and MARKER not in result.text
    result = clients["admin"].put("/api/admin/settings", json={MARKER: 1})
    assert result.status_code == 400 and MARKER not in result.text


def test_configuration_and_database_error_strings_do_not_include_secrets(app):
    s = Settings(secret_key=MARKER, google_client_secret=MARKER, ai_api_key=MARKER, database_url=MARKER)
    assert MARKER not in repr(s)
    with app.state.SessionLocal() as db, pytest.raises(SQLAlchemyError) as error:
        db.execute(text("SELECT :private FROM nonexistent_table"), {"private": MARKER})
    assert MARKER not in str(error.value)


def test_db_error_with_failing_row_detail_is_not_echoed_or_logged(app, clients, monkeypatch, caplog):
    def fail(*args, **kwargs):
        raise DataError("INSERT", {"note": MARKER}, ValueError("row " + MARKER))

    monkeypatch.setattr(app.state.SessionLocal.class_, "execute", fail)
    res = clients["prof"].get("/api/me")
    assert res.status_code == 500 and res.json()["error"] == "database_error"
    assert MARKER not in caplog.text and MARKER not in res.text
    assert "database request failed: ValueError" in caplog.text
    assert res.headers["cache-control"] == "no-store"
