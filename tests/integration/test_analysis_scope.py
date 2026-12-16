"""Feature controls must apply before loading or analyzing any feedback."""
from unittest.mock import Mock

import pytest
from sqlalchemy import event

from app.infra.ai_client import AnthropicClient, ExternalAIError, scrub
from app.services import analysis_service
from tests.board_helpers import submit


@pytest.mark.parametrize("source", ["suggestions", "survey"])
def test_disabled_feedback_cannot_be_loaded_by_analysis(app, clients, monkeypatch, source):
    # A fake client is a tripwire. This test does not make any external requests.
    settings = app.state.settings
    settings.ai_mode = "external"
    settings.feature_suggestions = source != "suggestions"
    settings.feature_surveys = source != "survey"
    collect = Mock(return_value=["비활성화한 기능의 데이터"])
    monkeypatch.setattr(analysis_service, "collect_texts", collect)
    app.state.ai_client = Mock()
    for actor in ("prof", "admin"):
        res = clients[actor].post("/api/analysis", json={"source": source, "survey_id": 1})
        assert res.status_code == 503 and res.json()["error"] == "feature_disabled"
    assert clients["s1"].post("/api/analysis", json={"source": source}).status_code == 403
    collect.assert_not_called()
    app.state.ai_client.analyze.assert_not_called()


def test_only_eligible_text_reaches_a_fake_adapter_and_no_connection_stays_open(app, clients):
    staff, student = clients["prof"], clients["s1"]
    for label in ("분석 대상", "보관함 내용", "휴지통 내용"):
        assert submit(student, {"category": "other", "content": label}).status_code == 201
    data = {r["content"]: r["id"] for r in staff.get("/api/suggestions").json()}
    assert staff.put(f"/api/suggestions/{data['보관함 내용']}/status", json={"status": "archived"}).status_code == 200
    assert staff.post(f"/api/suggestions/{data['휴지통 내용']}/trash").status_code == 204
    assert staff.post(f"/api/suggestions/{data['분석 대상']}/replies", json={
        "content": "담당자 메모", "audience": "staff",
    }).status_code == 201
    statements = []

    @event.listens_for(app.state.engine, "before_cursor_execute")
    def trace(conn, cursor, statement, *args):
        statements.append(statement.lower())

    client = Mock()
    app.state.settings.ai_mode = "external"
    app.state.ai_client = client

    def analyze(items):
        assert items == ["분석 대상"]
        assert app.state.engine.pool.checkedout() == 0
        return {"summary": "요약", "themes": [
            {"title": "근거 확인", "kind": "other", "item_ids": [0, 0, 20, -1, False]},
            {"title": "잘못된 참조", "item_ids": [False]},
        ]}

    client.analyze.side_effect = analyze
    try:
        data = staff.post("/api/analysis", json={"source": "suggestions"}).json()
    finally:
        event.remove(app.state.engine, "before_cursor_execute", trace)
    assert not any(("receipt_hash" in query or "suggestion_replies" in query) for query in statements)
    assert data["themes"] == [{"title": "근거 확인", "kind": "other", "count": 1, "examples": ["분석 대상"]}]
    client.analyze.assert_called_once()


@pytest.mark.parametrize("text", ["+82 10-1234-5678", "010.1234.5678", "02-123-4567", "０１０－９８７６－５４３２",
                                "010\u200b-1234-5678"])
def test_telephone_variants_are_masked_before_optional_processing(text):
    assert scrub("문의 " + text + " 입니다") == "문의 [전화번호] 입니다"


def test_analysis_explains_truncation_without_extra_calls(app, monkeypatch):
    texts = ["하나"] * 210
    monkeypatch.setattr(analysis_service, "collect_texts", lambda *_: texts)
    fake = Mock()
    fake.analyze.return_value = {"summary": "", "themes": []}
    with app.state.SessionLocal() as db:
        result = analysis_service.analyze(db, "external", fake, "suggestions", None)
    assert result["total"] == 200
    assert "210" in result["notice"] and "200" in result["notice"]
    fake.analyze.assert_called_once()


@pytest.mark.parametrize("raw", [[], None, {"content": [None]}, {"content": [{"text": 100}]}])
def test_bad_provider_envelope_fails_closed_without_network(monkeypatch, raw):
    response = Mock()
    response.json.return_value = raw
    monkeypatch.setattr("app.infra.ai_client.httpx.post", Mock(return_value=response))
    with pytest.raises(ExternalAIError):
        AnthropicClient("unused", "unused").analyze(["가상 응답"])
