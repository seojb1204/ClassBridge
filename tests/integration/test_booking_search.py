from datetime import timedelta

from fastapi.testclient import TestClient

from tests.conftest import future_day, make_slots


def test_roster_pages_with_literal_query_linked_and_guest_students(clients):
    prof = clients["prof"]
    slot = make_slots(prof, end="10:30", kind="group", capacity=4)[0]
    ids = []
    for i, name in enumerate(["한_봄", "한%여름", "가을", "한겨울"]):
        caller = clients["s1"] if i == 0 else prof
        result = caller.post("/api/bookings", json={"slot_id": slot, "applicant_name": name,
                                                     "student_number": f"2026{i}", "topic": "기록전용"})
        assert result.status_code == 201, result.text
        ids.append(result.json()["id"])
    prof.put(f"/api/bookings/{ids[0]}/note", json={"note": "비공개메모"})
    assert prof.post(f"/api/bookings/{ids[1]}/cancel", json={"reason": "테스트"}).is_success
    base = "/api/bookings"
    assert [row["id"] for row in prof.get(base).json()] == ids
    for offset, want in [(0, ids[:2]), (2, ids[2:]), (4, [])]:
        page = prof.get(f"{base}?limit=2&offset={offset}")
        assert page.status_code == 200 and page.headers["X-Total-Count"] == "4"
        assert [r["id"] for r in page.json()] == want
    assert [r["id"] for r in prof.get(f"{base}?offset=3").json()] == ids[3:]

    def search(q, **kwargs):
        response = clients["admin"].post(base + "/search", json={"q": q, **kwargs})
        assert response.is_success, response.text
        return [r["id"] for r in response.json()], int(response.headers["X-Total-Count"])

    assert search("한", limit=1, offset=1) == ([ids[1]], 3)
    assert search("한", status="booked") == ([ids[0], ids[3]], 2)
    assert search("S1@TEST.AC.KR") == ([ids[0]], 1)
    assert search("가을", start=str(future_day()), days=1) == ([ids[2]], 1)
    assert search("한", from_date=str(future_day() + timedelta(days=1))) == ([], 0)
    assert search("20263") == ([ids[3]], 1)
    assert search("_") == ([ids[0]], 1)
    assert search("%") == ([ids[1]], 1)
    assert search("기록전용") == search("비공개메모") == ([], 0)


def test_roster_search_is_staff_only_and_bounded(app, clients):
    path = "/api/bookings/search"
    assert TestClient(app).post(path, json={"q": "한"}).status_code == 401
    assert clients["s1"].post(path, json={"q": "한"}).status_code == 403
    prof = clients["prof"]
    for bounds in [{"q": "a" * 101}, {"limit": 101}, {"offset": -1}, {"days": 371}]:
        assert prof.post(path, json={"q": "한", **bounds}).status_code == 422
    assert prof.get("/api/bookings?limit=0").status_code == 422
