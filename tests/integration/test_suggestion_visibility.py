"""Private text is only returned to its intended audience, including old records."""
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import AuditLog, Suggestion
from app.models.suggestion import SuggestionReply


def test_old_clients_and_memos_are_private_even_after_receipt_answer_or_restore(app, clients):
    prof, admin = clients["prof"], clients["admin"]
    guest = TestClient(app)
    token = guest.post("/api/suggestions/anonymous", headers={"X-Anonymous-Submit": "1"},
                       json={"category": "other", "content": "가상 시설 질문"}).json()["receipt_token"]

    def receipt():
        return guest.post("/api/suggestions/receipt", json={"token": token})

    sid = receipt().json()["id"]
    path = f"/api/suggestions/{sid}"
    with app.state.SessionLocal.begin() as db:
        db.add(SuggestionReply(id="old", suggestion_id=sid, content="업데이트 전 문구", created_on=date(2026, 1, 1)))

    assert receipt().json()["replies"] == []
    assert prof.post(path + "/replies", json={"content": "오래된 탭 메모"}).status_code == 201
    assert admin.post(path + "/replies", json={"content": "전용 메모", "audience": "staff"}).status_code == 201
    assert prof.post(path + "/replies", json={"content": "허용 안 됨", "audience": "public"}).status_code == 400
    assert prof.post(path + "/replies", json={"content": "답장", "audience": "receipt"}).status_code == 201
    for role in (prof, admin):
        rows = role.get("/api/suggestions").json()
        assert rows == role.post("/api/suggestions/search", json={"query": "시설"}).json()
        item = rows[0]
        assert item["can_reply_to_receipt"]
        assert len(item["internal_notes"]) == 3
        assert [note["content"] for note in item["internal_notes"] if note["legacy"]] == ["업데이트 전 문구"]
        assert [r["content"] for r in item["replies"]] == ["답장"]
        assert token not in str(rows) and "receipt_hash" not in str(rows)

    assert prof.post(path + "/trash").status_code == 204
    assert receipt().status_code == 404
    assert prof.post(path + "/restore").status_code == 204
    visible = receipt().json()
    assert [r["content"] for r in visible["replies"]] == ["답장"]
    for hidden in ("업데이트 전 문구", "메모", "internal_notes", "can_reply_to_receipt", "receipt_hash", "audience"):
        assert hidden not in str(visible)
    assert clients["s1"].get("/api/suggestions/public").json() == []
    assert clients["s1"].post(path + "/replies", json={"content": "불가", "audience": "receipt"}).status_code == 403
    changed = admin.put(path + "/status", json={"status": "archived", "expected_status": "new"})
    assert changed.status_code == 409
    assert admin.put(path + "/status", json={"status": "archived", "expected_status": "reviewed"}).status_code == 200
    with app.state.SessionLocal() as db:
        audits = list(db.scalars(select(AuditLog).where(AuditLog.target_id == sid)))
        assert len([a for a in audits if a.action == "suggestion.memo"]) == 2
        assert all("메모" not in str(a.detail) and token not in str(a.detail) for a in audits)


def test_legacy_public_replies_and_private_items_without_links(app, clients):
    day = date(2026, 1, 1)
    with app.state.SessionLocal.begin() as db:
        for sid in ("public", "private"):
            db.add(Suggestion(id=sid, submitted_on=day, content=sid, category="lecture", is_public=sid == "public"))
            db.flush()
            db.add(SuggestionReply(id=sid, suggestion_id=sid, created_on=day, content=sid + " response"))
    prof = clients["prof"]
    assert not any(s["can_reply_to_receipt"] for s in prof.get("/api/suggestions").json())
    assert prof.post("/api/suggestions/private/replies", json={
        "content": "링크 없음", "audience": "receipt",
    }).status_code == 409
    for audience in ("staff", "receipt"):
        assert prof.post("/api/suggestions/public/replies", json={
            "content": "공개 금지", "audience": audience,
        }).status_code == 400
    board = clients["s1"].get("/api/suggestions/public").json()
    assert [r["content"] for r in board[0]["replies"]] == ["public response"]
    assert "internal_notes" not in str(board) and "private" not in str(board)
