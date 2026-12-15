"""Concurrent editing, anonymous grouping, optional answers and query counts."""
from io import BytesIO

import pytest
from openpyxl import load_workbook
from sqlalchemy import event

from app.core.errors import Conflict
from app.models import Survey, User
from app.services import survey_service
from tests.integration.test_surveys import _answers, _published


def draft(prof):
    return prof.post("/api/surveys", json={"title": "안내", "min_results": 2, "questions": [
        {"qtype": "long", "title": "선택 문항"},
    ]}).json()


def test_save_publish_close_and_trash_check_what_staff_reviewed(clients):
    prof, admin = clients["prof"], clients["admin"]
    item = draft(prof)
    path = f"/api/surveys/{item['id']}"
    reviewed = {"expected_revision": item["revision"]}
    fresh = admin.patch(path, json={"title": "정정", **reviewed}).json()
    assert fresh["revision"] != item["revision"]
    assert prof.patch(path, json={"title": "덮어쓰기", **reviewed}).status_code == 409
    for action in ("publish", "trash"):
        blocked = prof.post(path + "/" + action, json=reviewed)
        assert blocked.status_code == 409 and blocked.json()["error"] == "stale_survey"
    assert prof.get(path).json()["title"] == "정정"
    published = prof.post(path + "/publish", json={"expected_revision": fresh["revision"]}).json()
    assert published["status"] == "published"
    assert admin.post(path + "/close", json=reviewed).status_code == 409
    student = clients["s1"]
    assert "revision" not in student.get(f"/api/surveys/student/{item['id']}").json()
    assert student.post(path + "/responses", json={"answers": {}}).status_code == 201
    # Participation must not change the precondition for metadata edits.
    assert prof.post(path + "/close", json={"expected_revision": published["revision"]}).status_code == 200
    assert prof.patch(path, json={"description": "설명만 수정"}).status_code == 200
    assert prof.patch(path, json={"closes_at": None}).status_code == 409


def test_defaults_and_validation_do_not_change_the_anonymity_threshold(clients):
    prof, admin, student = clients["prof"], clients["admin"], clients["s1"]
    assert admin.put("/api/admin/settings", json={"survey_min_results": 9}).status_code == 200
    assert prof.get("/api/surveys/defaults").json() == {"min_results": 9}
    assert student.get("/api/surveys/defaults").status_code == 403
    for body in ({"min_results": True}, {"opens_at": "2027-01-01T10:00"}, {"closes_at": "2027-01-02T10:00"}):
        assert prof.post("/api/surveys", json={"title": "자료", **body}).status_code == 422
    sid, qids = _published(prof)
    for value in (True, 3.2):
        body = {"answers": _answers(qids, scale=value)}
        assert student.post(f"/api/surveys/{sid}/responses", json=body).status_code == 422
    assert prof.get(f"/api/surveys/{sid}/results").json()["response_count"] == 0


def test_list_actions_check_visible_metadata_and_confirmed_count(clients):
    p, a, s = (clients[key] for key in ("prof", "admin", "s1"))
    item = draft(p)
    path = f"/api/surveys/{item['id']}"

    def snapshot(trash=False):
        row = p.get("/api/surveys", params={"trash": trash}).json()[0]
        return {"expected_updated_at": row["updated_at"], "response_count": row["response_count"]}

    old = snapshot()
    assert a.patch(path, json={"questions": [{"title": "교체됨", "qtype": "long"}]}).status_code == 200
    assert p.post(path + "/trash", json=old).status_code == 409
    assert a.post(path + "/publish").status_code == 200
    old = snapshot()
    assert s.post(path + "/responses", json={"answers": {}}).status_code == 201
    assert p.post(path + "/trash", json=old).status_code == 409
    assert p.post(path + "/trash", json=snapshot()).status_code == 204
    removed = snapshot(True)
    assert a.post(path + "/restore", json=removed).status_code == 204
    assert a.post(path + "/trash", json=snapshot()).status_code == 204
    assert p.post(path + "/restore", json=removed).status_code == 409
    assert p.post(path + "/purge", json={**removed, "confirmation": "영구 삭제"}).status_code == 409
    assert snapshot(True)["response_count"] == 1


def test_save_returns_own_revision_even_if_another_editor_immediately_changes_it(app, clients):
    p, a = clients["prof"], clients["admin"]
    sid = draft(p)["id"]
    path = f"/api/surveys/{sid}"
    with app.state.SessionLocal() as db:
        actor = db.get(User, db.get(Survey, sid).created_by_id)

        @event.listens_for(db, "after_commit", once=True)
        def edit_again(_):
            assert a.patch(path, json={"title": "다른 담당자의 수정"}).status_code == 200

        saved = survey_service.update(db, actor, sid, title="저장한 초안", fields_set={"title"})
        assert saved.title == "저장한 초안"
        assert p.post(path + "/publish", json={"expected_revision": saved.revision}).status_code == 409
    assert p.get(path).json()["status"] == "draft"


def test_export_includes_optional_blank_response_once_and_list_does_not_load_questions(app, clients):
    p, a, b = (clients[key] for key in ("prof", "s1", "s2"))
    item = draft(p)
    path = f"/api/surveys/{item['id']}"
    assert p.post(path + "/publish").status_code == 200
    assert a.post(path + "/responses", json={"answers": {}}).status_code == 201
    assert p.get(path + "/export.xlsx").status_code == 409
    answers = {str(item["questions"][0]["id"]): "의견 하나"}
    assert b.post(path + "/responses", json={"answers": answers}).status_code == 201
    queries = []

    @event.listens_for(app.state.engine, "before_cursor_execute")
    def count(conn, cursor, stmt, *args):
        queries.append(stmt.lower())

    try:
        for client, route in ((a, "/api/surveys/student/list"), (p, "/api/surveys")):
            assert len(client.get(route).json()) == 1
        assert not any("from survey_questions" in q for q in queries)
        queries.clear()
        data = p.get(path + "/export.xlsx")
        assert sum("survey_answers" in q for q in queries) == 1
    finally:
        event.remove(app.state.engine, "before_cursor_execute", count)
    rows = list(load_workbook(BytesIO(data.content))["응답"].values)
    assert len(rows) == 3 and rows[0] == ("선택 문항",)
    assert {row[0] for row in rows[1:]} == {None, "의견 하나"}
    results = p.get(path + "/results").json()
    assert results["response_count"] == 2 and results["questions"][0]["answered"] == 1


def test_preloaded_public_link_cannot_submit_after_another_session_closes(app, clients):
    p = clients["prof"]
    s = p.post("/api/surveys", json={"title": "링크", "access_mode": "anonymous",
                                     "questions": [{"qtype": "long", "title": "의견"}]}).json()
    path = f"/api/surveys/{s['id']}"
    assert p.post(path + "/publish").status_code == 200
    with app.state.SessionLocal() as db:
        preloaded = db.get(Survey, s["id"])
        assert preloaded.status == "published"
        assert p.post(path + "/close").status_code == 200
        with pytest.raises(Conflict) as exc:
            survey_service.submit(db, None, s["id"], {}, browser_hash="a" * 64)
        assert exc.value.code == "survey_closed"
    assert p.get(path + "/results").json()["response_count"] == 0
