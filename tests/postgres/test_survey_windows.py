"""Late submissions must revalidate state even if a public link was already opened."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event

import pytest
from sqlalchemy import event, func, select

from app.core.errors import Conflict
from app.db import utcnow
from app.models import GuestParticipation, Response, Survey
from app.services import survey_service
from tests.conftest import PG_URL, PROF, login
from tests.integration.test_public_surveys import create
from tests.postgres.test_pg import pg_app  # noqa: F401

pytestmark = pytest.mark.skipif(not PG_URL, reason="TEST_PG_URL 미설정")


@pytest.mark.parametrize("change", ["close", "timeout"])
def test_anonymous_submission_waiting_behind_edit_rechecks_survey_and_time(pg_app, change, monkeypatch):  # noqa: F811
    survey = create(login(pg_app, PROF))
    sid = survey["id"]
    answers = {str(survey["questions"][0]["id"]): "질문 예시"}
    clock = [utcnow()]
    monkeypatch.setattr(survey_service, "utcnow", lambda: clock[0])
    waiting = Event()

    def on_select(conn, cursor, stmt, *args):
        if "FOR SHARE" in stmt and "FROM surveys" in stmt:
            waiting.set()

    def submit():
        with pg_app.state.SessionLocal() as db:
            # Public token was checked against the previously committed row.
            initial = db.get(Survey, sid)
            assert initial.status == "published"
            with pytest.raises(Conflict) as conflict:
                survey_service.submit(db, None, sid, answers, browser_hash="a" * 64)
            return conflict.value.code

    with pg_app.state.SessionLocal.begin() as db:
        db.get(Survey, sid).closes_at = clock[0] + timedelta(minutes=20)
    event.listen(pg_app.state.engine, "before_cursor_execute", on_select)
    try:
        with ThreadPoolExecutor(1) as pool:
            with pg_app.state.SessionLocal.begin() as db:
                current = db.get(Survey, sid, with_for_update=True)
                pending = pool.submit(submit)
                assert waiting.wait(5)
                if change == "close":
                    current.status = "closed"
                else:
                    clock[0] += timedelta(minutes=20)
            assert pending.result(timeout=5) == "survey_closed"
    finally:
        event.remove(pg_app.state.engine, "before_cursor_execute", on_select)
    with pg_app.state.SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(GuestParticipation)) == 0
        assert db.scalar(select(func.count()).select_from(Response)) == 0


def test_other_respondents_can_submit_while_survey_has_a_shared_lock(pg_app):  # noqa: F811
    survey = create(login(pg_app, PROF))
    sid = survey["id"]
    with pg_app.state.SessionLocal.begin() as db, pg_app.state.SessionLocal() as respondent:
        db.scalar(select(Survey).where(Survey.id == sid).with_for_update(read=True))
        from sqlalchemy import text
        respondent.execute(text("SET LOCAL lock_timeout = '2s'"))
        survey_service.submit(respondent, None, sid, {str(survey["questions"][0]["id"]): "선택"},
                              browser_hash="b" * 64)
        assert db.scalar(select(func.count()).select_from(Response)) == 1
