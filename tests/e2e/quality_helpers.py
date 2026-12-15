"""Local test fixture operations. UI actions stay in each scenario."""
from datetime import date, timedelta

from playwright.sync_api import Page, expect

from tests.e2e.test_e2e import SHOTS, Session


def request(s: Session, method: str, path: str, payload=None):
    assert s.base.startswith("http://127.0.0.1:") and path.startswith("/api/")
    csrf = s.ctx.request.get(s.base + "/api/me").json()["csrf_token"]
    res = s.ctx.request.fetch(s.base + path, method=method, data=payload,
                              headers={"X-CSRF-Token": csrf}, max_redirects=0)
    assert res.ok, (path, res.status, res.text())
    return res.json() if res.status != 204 else None


def capture(s: Session | Page, name: str):
    page = s.page if isinstance(s, Session) else s
    viewport = page.viewport_size
    assert page.evaluate("document.documentElement.scrollWidth") <= viewport["width"] + 1
    path = SHOTS / f"{name}-{viewport['width']}x{viewport['height']}.png"
    if isinstance(s, Session):
        s.capture(path, animations="disabled")
    else:
        page.screenshot(path=str(path), animations="disabled")


def go_to_day(prof: Session, day: date):
    # Enter the timetable again after fixtures were added by another client.
    prof.go("/bookings")
    prof.go("/slots")
    grid = prof.page.locator(".week-wrap")
    start = date.fromisoformat(grid.get_attribute("data-week-start"))
    direction = 1 if day >= start else -1
    for _ in range(abs((day - start).days // 7)):
        prof.page.get_by_role("button", name="다음 주" if direction == 1 else "이전 주", exact=True).click()
        start += timedelta(days=7 * direction)
        expect(grid).to_have_attribute("data-week-start", str(start))
