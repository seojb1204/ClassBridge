"""Accepted move reasons stay intact through both history projections and schema changes."""
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from app.main import create_app
from tests.conftest import PROF, login, make_settings, make_slots


def check_move_history(app, cfg):
    prof, student = login(app, PROF), login(app, "policy@example.test")
    old, new = make_slots(prof)
    before, after = "가" * 200, "나" * 200
    for ident, room in [(old, before), (new, after)]:
        assert prof.patch(f"/api/slots/{ident}", json={"location": room}).status_code == 200
    booking = student.post("/api/bookings", json={"slot_id": old}).json()
    path = f"/api/bookings/{booking['id']}"
    engine = app.state.engine
    history = prof.get(path + "/history").json()
    assert len(history) == 1
    command.upgrade(cfg, "head")
    assert prof.get(path + "/history").json() == history
    assert "ix_booking_events_booking_id" in {i["name"] for i in inspect(engine).get_indexes("booking_events")}
    reason = "학과 행사 일정 변경 " * 40
    reason = reason.ljust(498, "가") + "끝."
    assert len(reason) == 500
    change = prof.post(path + "/reschedule", json={
        "new_slot_id": new, "expected_slot_id": old, "reason": reason,
    })
    assert change.status_code == 200
    saved = prof.get(path + "/history").json()[-1]["detail"]
    assert saved.endswith(reason) and before in saved and after in saved
    update, = student.get(path + "/updates").json()
    assert update["detail"] == saved and update["action"] == "rescheduled"
    assert change.json()["id"] == booking["id"]
    with pytest.raises(RuntimeError, match="변경 이력"):
        command.downgrade(cfg, "0016")
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == (
            "0018" if engine.dialect.name == "postgresql" else "0017"
        )
        assert conn.scalar(text("SELECT detail FROM booking_events WHERE id=:id"), {"id": update["id"]}) == saved
        if conn.dialect.name == "sqlite":
            assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []


def test_sqlite_move_history_upgrade(tmp_path):
    url = f"sqlite:///{tmp_path}/history.db"
    cfg = Config("alembic.ini")
    cfg.attributes["database_url"] = url
    command.upgrade(cfg, "0016")
    app = create_app(make_settings(url))
    try:
        check_move_history(app, cfg)
    finally:
        app.state.engine.dispose()
