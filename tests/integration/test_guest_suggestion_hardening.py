"""Anonymous board, and spoofed X-Forwarded-For cannot dodge the rate limit."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.client_ip import client_address

PATH = "/api/suggestions/anonymous"
HEADERS = {"X-Anonymous-Submit": "1"}


def test_anonymous_cookie_check_has_no_identity_or_session_lookups(app, clients, monkeypatch):
    def no_query(*args, **kwargs):
        raise AssertionError("An anonymous capability check must not read student data")

    monkeypatch.setattr(app.state.SessionLocal.class_, "execute", no_query)
    url = "/api/auth/config"
    assert "private_suggestions_ready" not in clients["s1"].get(url).json()
    for client, expected in ((clients["s1"], False), (TestClient(app), True)):
        response = client.get(url, headers={"X-Anonymous-Check": "1"})
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        assert response.json()["private_suggestions_ready"] is expected
        assert not {"session", "email", "id", "csrf_token", "name"} & response.json().keys()


def test_guest_can_publish_but_signed_in_submission_is_closed(app, clients):
    from tests.board_helpers import DEFAULT

    body = {**DEFAULT, "category": "lecture", "content": "게시 요청", "is_public": True}
    assert clients["s1"].post(PATH, headers=HEADERS, json=body).status_code == 403
    assert clients["s1"].post("/api/suggestions", json=body).status_code == 405
    guest = TestClient(app)
    assert guest.post(PATH, json=body, headers=HEADERS).status_code == 201
    assert guest.get("/api/suggestions/board").json()["items"][0]["title"] == DEFAULT["title"]


def test_spoofed_forwarded_for_shares_the_proxy_appended_bucket(app):
    guest = TestClient(app)
    body = {"category": "other", "title": "질문", "content": "도배 시도", "pin": "582391", "is_public": True}
    for i in range(10):
        spoof = {**HEADERS, "X-Forwarded-For": f"10.0.0.{i}, 203.0.113.7"}
        assert guest.post(PATH, json=body, headers=spoof).status_code == 201
    spoof = {**HEADERS, "X-Forwarded-For": "10.9.9.9, 203.0.113.7"}
    assert guest.post(PATH, json=body, headers=spoof).status_code == 429
    other_client = {**HEADERS, "X-Forwarded-For": "10.9.9.9, 198.51.100.4"}
    assert guest.post(PATH, json=body, headers=other_client).status_code == 201


class _Req:
    def __init__(self, xff=None, host="1.2.3.4"):
        self.headers = {"x-forwarded-for": xff} if xff is not None else {}
        self.client = type("C", (), {"host": host})()


def test_client_address_uses_right_most_trusted_entries():
    assert client_address(_Req("evil, 203.0.113.7"), 1) == "203.0.113.7"
    assert client_address(_Req("evil, 203.0.113.7, 10.0.0.2"), 2) == "203.0.113.7"
    assert client_address(_Req("203.0.113.7"), 2) == "1.2.3.4"  # fewer hops than trusted: socket peer
    assert client_address(_Req(None), 1) == "1.2.3.4"
    assert client_address(_Req("evil, 203.0.113.7"), 0) == "1.2.3.4"
