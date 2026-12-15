"""The staff selector only returns the fields needed to verify an active account."""
from fastapi.testclient import TestClient

from app.models import User


def test_student_search_is_staff_only_limited_and_escapes_search_terms(app, clients):
    path = "/api/students/search"
    with app.state.SessionLocal.begin() as db:
        db.add_all([User(name="가상 동명이인", email=f"lookup{i}@example.test",
                         google_sub=f"dummy-{i}", is_active=i != 20) for i in range(22)])
        db.add(User(name="밑줄_100%", email="literal@example.test", google_sub="literal"))
    anon = TestClient(app)
    assert anon.post(path, json={}).status_code == 401
    assert clients["s1"].post(path, json={"q": "가상"}).status_code == 403
    for staff in [clients["admin"], clients["prof"]]:
        first = staff.post(path, json={"q": "가상"}).json()
        assert len(first["items"]) == 20 and first["has_more"]
        for row in first["items"]:
            assert set(row) == {"id", "name", "email"} and row["name"] == "가상 동명이인"
        last = staff.post(path, json={"q": "가상", "offset": 20}).json()
        assert len(last["items"]) == 1 and not last["has_more"]
        assert {r["id"] for r in first["items"]}.isdisjoint({last["items"][0]["id"]})
        assert last["items"][0]["email"] == "lookup21@example.test"
        assert staff.post(path, json={"q": " Lookup21@ "}).json()["items"] == last["items"]
        assert staff.post(path, json={"q": "lookup20@"}).json()["items"] == []
        for query in ("_", "%"):
            literal = staff.post(path, json={"q": query}).json()
            assert [r["name"] for r in literal["items"]] == ["밑줄_100%"]
        assert staff.post(path, json={"offset": -1}).status_code == 422
        assert staff.post(path, json={"q": "a" * 321}).status_code == 422
        all_rows = staff.get("/api/students").json()
        assert len(all_rows) == 25 and not any(r["email"] == "lookup20@example.test" for r in all_rows)
