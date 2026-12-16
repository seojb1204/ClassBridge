"""Private text is only returned to its intended audience, including old records."""
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import AuditLog, Suggestion
from app.models.suggestion import SuggestionReply


def test_old_clients_and_memos_are_private_even_after_receipt_answer_or_restore(app, clients):
    prof, admin = clients["prof"], clients["admin"]
    from tests.board_helpers import legacy

    guest = TestClient(app)
    with app.state.SessionLocal.begin() as db:
        token = legacy(db, "가상 시설 질문")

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


def test_pin_permissions_and_revision(app, clients):
    from tests.board_helpers import DEFAULT, HEADERS, submit

    guest = TestClient(app)
    base = "/api/suggestions"
    body = {"category": "other", "content": "내용 검사", "title": "비밀 제목"}
    for bad in ("123", "1234567", 923847, "12a456"):
        assert submit(guest, dict(body, pin=bad)).status_code in (400, 422)
    assert clients["s1"].post(base + "/anonymous", json={**DEFAULT, **body}, headers=HEADERS).status_code == 403
    number = submit(guest, body).json()["number"]
    listing = guest.get(base + "/board")
    assert listing.json()["items"][0]["title"] is None
    assert "비밀 제목" not in listing.text and "내용 검사" not in listing.text
    post = {"number": number, "pin": DEFAULT["pin"]}
    read = base + "/board/read"
    change = base + "/board/change"
    assert guest.post(read, headers=HEADERS, json={"number": number}).status_code == 403
    assert guest.post(read, headers=HEADERS, json=post).json()["content"] == body["content"]
    edit = dict(post, **body, action="edit", revision=1)
    assert guest.post(change, headers=HEADERS, json=edit).status_code == 200
    assert guest.post(change, headers=HEADERS, json=edit).status_code == 409
    staff = clients["admin"]
    row = staff.get(base).json()[0]
    assert row["board_number"] == number and "pin_hash" not in row
    path = base + "/" + row["id"]
    for audience in ("staff", "receipt"):
        r = staff.post(path + "/replies", json={"content": audience, "audience": audience})
        assert r.status_code == 201
    result = guest.post(read, headers=HEADERS, json=post).json()
    assert [r["content"] for r in result["replies"]] == ["receipt"]
    assert guest.post(change, headers=HEADERS, json=dict(edit, revision=2)).status_code == 409
    assert guest.post(change, headers=HEADERS, json=dict(post, action="delete", revision=2)).status_code == 200
    assert staff.post(path + "/restore").status_code in (400, 409)
    assert guest.post(read, headers=HEADERS, json=post).status_code == 404


def test_existing_eight_digit_post_and_public_short_pin(app):
    from tests.board_helpers import HEADERS, submit

    guest = TestClient(app)
    base = "/api/suggestions/board"
    data = {"category": "other", "title": "공개 질문", "content": "공개 내용", "is_public": True, "pin": "0000"}
    number = submit(guest, data).json()["number"]
    assert len(number) == 6
    delete = {"number": number, "pin": "1111", "action": "delete", "revision": 1}
    assert guest.post(base + "/change", headers=HEADERS, json=delete).status_code == 403
    assert guest.post(base + "/change", headers=HEADERS, json=dict(delete, pin="0000")).is_success
    number = submit(guest, dict(data, is_public=False, pin="039182")).json()["number"]
    with app.state.SessionLocal.begin() as db:
        db.scalar(select(Suggestion).where(Suggestion.board_number == number)).board_number = "81390526"
    result = guest.post(base + "/read", headers=HEADERS, json={"number": "81390526", "pin": "039182"})
    assert result.json()["content"] == data["content"]
