"""Local test fixture operations. UI actions stay in each scenario."""
from tests.e2e.test_e2e import SHOTS, Session


def request(s: Session, method: str, path: str, payload=None):
    assert s.base.startswith("http://127.0.0.1:") and path.startswith("/api/")
    csrf = s.ctx.request.get(s.base + "/api/me").json()["csrf_token"]
    res = s.ctx.request.fetch(s.base + path, method=method, data=payload,
                              headers={"X-CSRF-Token": csrf}, max_redirects=0)
    assert res.ok, (path, res.status, res.text())
    return res.json() if res.status != 204 else None


def capture(s: Session, name: str):
    page = s.page
    viewport = page.viewport_size
    assert page.evaluate("document.documentElement.scrollWidth") <= viewport["width"] + 1
    page.screenshot(path=str(SHOTS / f"{name}-{viewport['width']}x{viewport['height']}.png"),
                    animations="disabled")
