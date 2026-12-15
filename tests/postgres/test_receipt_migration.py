"""Only exercise a disposable local PostgreSQL database under the pg_app fixture."""
import hashlib

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import text

from tests.conftest import PG_URL, PROF, login
from tests.postgres.test_pg import _alembic, pg_app  # noqa: F401

pytestmark = pytest.mark.skipif(not PG_URL, reason="TEST_PG_URL 미설정")


def test_private_legacy_notes_are_preserved_without_new_delivery_on_upgrade(pg_app):  # noqa: F811
    engine = pg_app.state.engine
    token = "a" * 43
    command.downgrade(_alembic(PG_URL), "0015")
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO suggestions (id, category, content, submitted_on, status, is_public, receipt_hash)
            VALUES ('old-private', 'other', 'private', CURRENT_DATE, 'new', false, :digest),
                   ('old-public', 'other', 'public', CURRENT_DATE, 'new', true, NULL)
        """), {"digest": hashlib.sha256(token.encode()).hexdigest()})
        conn.execute(text("""
            INSERT INTO suggestion_replies (id, suggestion_id, content, created_on)
            VALUES ('old-a', 'old-private', 'memo', CURRENT_DATE),
                   ('old-b', 'old-public', 'public reply', CURRENT_DATE)
        """))
    command.upgrade(_alembic(PG_URL), "head")
    prof = login(pg_app, PROF)
    staff = {s["id"]: s for s in prof.get("/api/suggestions").json()}
    assert staff["old-private"]["internal_notes"][0]["content"] == "memo"
    assert staff["old-private"]["internal_notes"][0]["legacy"]
    public = prof.get("/api/suggestions/public").json()
    assert len(public) == 1 and public[0]["replies"][0]["content"] == "public reply"
    guest = TestClient(pg_app)
    assert guest.post("/api/suggestions/receipt", json={"token": token}).json()["replies"] == []
    res = prof.post("/api/suggestions/old-private/replies", json={"content": "reply", "audience": "receipt"})
    assert res.status_code == 201
    with pytest.raises(RuntimeError, match="전달 범위"):
        command.downgrade(_alembic(PG_URL), "0015")
    result = guest.post("/api/suggestions/receipt", json={"token": token}).json()
    assert [r["content"] for r in result["replies"]] == ["reply"]
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT COUNT(*) FROM suggestion_replies")) == 3
