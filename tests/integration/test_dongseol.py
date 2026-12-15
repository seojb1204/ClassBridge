"""The production broker boundary is mocked. Never contact a live identity provider."""
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient

from app.routers.auth import broker


def test_dongseol_roundtrip_and_revocation(app, monkeypatch):
    monkeypatch.setenv("DS_ORIGIN", "https://login.example.test")
    monkeypatch.setenv("DS_CLIENT_KEY", "local-test-only-" * 4)
    active = set()

    async def fake(action, **body):
        if action == "exchange":
            assert body["code"] == "test" and body["verifier"]
            return dict(name="학생", sub="dummy", email="student@test.ac.kr", sid="test", ttl=2592000)
        if action == "bind":
            active.add(body["local"])
        elif action == "check":
            return {"active": body["local"] in active}
        else:
            assert action == "logout"
            active.remove(body["local"])
        return {}

    monkeypatch.setattr(broker, "call", fake)
    client = TestClient(app, base_url="https://testserver", follow_redirects=False)
    assert client.get("/api/auth/config").json()["dongseol"]

    def start():
        response = client.get("/auth/google/login?remember=true&survey=15")
        location = urlsplit(response.headers["location"])
        assert location.hostname == "login.example.test"
        params = parse_qs(location.query)
        assert params["remember"] == ["1"] and params["client"] == ["class"]
        return params["state"][0]

    def finish(state):
        return client.get("/auth/google/callback", params={"state": state, "code": "test"})

    start()
    assert finish("wrong").status_code == 400
    response = finish(start())
    assert response.status_code == 200 and "/#/surveys/take/15" in response.text
    assert "Max-Age=2592000" in response.headers["set-cookie"]
    me = client.get("/api/me")
    assert me.headers["X-Window-Stamp"] == client.get("/api/session-window").json()["stamp"]
    assert client.post("/auth/logout", headers={"X-CSRF-Token": me.json()["csrf_token"]}).status_code == 200
    assert not active and client.get("/api/me").status_code == 401
    assert finish(start()).status_code == 200
    active.clear()
    assert client.get("/api/session-window").status_code == 401
    assert client.get("/api/me").status_code == 401
