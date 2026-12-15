"""Shared computer and reconnect flows with local, disposable browser contexts."""
import os

import pytest
from playwright.sync_api import expect

from tests.e2e.test_e2e import MOBILE, PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


@pytest.mark.parametrize("use_channel", [True, False])
def test_logout_removes_private_dialog_in_another_tab(server, browser, use_channel):  # noqa: F811
    base, _ = server
    s = Session(browser, base, "prof@test.ac.kr", PC)
    if not use_channel:
        s.ctx.add_init_script("delete window.BroadcastChannel")
        s.page.reload()
        expect(s.page.get_by_role("button", name="로그아웃", exact=True)).to_be_visible()
    other = s.ctx.new_page()
    other.goto(base + "/#/slots/new")
    other.get_by_label("장소", exact=True).fill("남아서는 안 되는 상담 초안")
    s.page.get_by_role("button", name="로그아웃", exact=True).click()
    for page in (s.page, other):
        expect(page.get_by_role("button", name="개발용 로그인")).to_be_visible()
        expect(page.get_by_role("dialog")).to_have_count(0)
        expect(page.locator("#nav a")).to_have_count(0)
        expect(page.locator("body")).not_to_contain_text("교수자 · 관리자")
    expect(other.get_by_text("다른 탭에서 로그아웃했습니다.")).to_be_visible()
    assert s.ctx.request.get(base + "/api/me").status == 401
    s.close()


def test_revoked_session_returns_to_login_then_recovers(server, browser):  # noqa: F811
    base, _ = server
    s = Session(browser, base, "revoked@example.test", MOBILE, service_workers="block")
    system = Session(browser, base, "admin@test.ac.kr", PC, service_workers="block")
    uid = s.ctx.request.get(base + "/api/me").json()["id"]
    csrf = system.ctx.request.get(base + "/api/me").json()["csrf_token"]

    def activate(active):
        result = system.ctx.request.put(
            f"{base}/api/admin/users/{uid}/active", data={"is_active": active}, headers={"X-CSRF-Token": csrf}
        )
        assert result.ok

    activate(False)
    s.page.get_by_role("link", name="내 예약", exact=True).click()
    expect(s.page.get_by_text("로그인이 만료되었거나", exact=False)).to_be_visible()
    expect(s.page.locator("#mobile-tabs")).to_be_hidden()
    s.shot("session_expired")
    activate(True)
    s.page.get_by_label("이메일").fill("revoked@example.test")
    s.page.get_by_role("button", name="개발용 로그인").click()
    expect(s.page.get_by_role("link", name="내 예약")).to_be_visible()
    s.close()
    system.close()


def test_network_error_is_retryable_without_signing_out(server, browser):  # noqa: F811
    base, _ = server
    s = Session(browser, base, "retry@example.test", PC, service_workers="block")
    s.page.route("**/api/me", lambda r: r.abort(), times=1)
    s.page.reload()
    expect(s.page.get_by_role("alert")).to_contain_text("네트워크 오류")
    s.page.get_by_role("button", name="다시 시도").click()
    expect(s.page.get_by_role("link", name="내 예약")).to_be_visible()
    assert s.ctx.request.get(base + "/api/me").ok
    assert all("ERR_FAILED" in msg for msg in s.errors)
    s.errors.clear()
    s.close()


def test_remembered_session_survives_reload_and_timeout_limit(server, browser):  # noqa: F811
    base, _ = server
    ctx = browser.new_context(viewport=MOBILE)
    try:
        page = ctx.new_page()
        page.goto(base)
        page.get_by_role("checkbox", name="이 기기에서 30일간 로그인 유지").check()
        page.get_by_label("이메일").fill("remember@example.test")
        page.get_by_role("button", name="개발용 로그인").click()
        expect(page.get_by_role("link", name="내 예약")).to_be_visible()
        data = ctx.request.get(base + "/api/me").json()
        assert 29 * 86400 < data["session_remaining_seconds"] <= 30 * 86400
        page.reload()
        expect(page.get_by_role("link", name="내 예약")).to_be_visible()
        assert ctx.request.get(base + "/api/me").json()["id"] == data["id"]
        for storage in page.evaluate("[JSON.stringify(localStorage), JSON.stringify(sessionStorage)]"):
            assert data["csrf_token"] not in storage and data["email"] not in storage
    finally:
        ctx.close()


def test_student_preferences_survive_upgrade_without_storing_a_raw_account(server, browser):  # noqa: F811
    base, _ = server
    s = Session(browser, base, "first-prefs@test.ac.kr", MOBILE, service_workers="block")
    page = s.page
    first = s.ctx.request.get(base + "/api/me").json()
    prefix = f"classbridge:{first['id']}:"
    version = "2026-12-10T01:25:19.412Z"
    legacy = {prefix + "student-calendar-view": "week", f"classbridge:{first['email']}:announcement-read": version}
    page.evaluate("values => Object.assign(localStorage, values)", legacy)
    page.reload()
    calendar = page.get_by_role("button", name="달력형", exact=True)
    expect(calendar).to_have_attribute("aria-pressed", "true")
    storage = page.evaluate("Object.fromEntries(Object.entries(localStorage))")
    assert not legacy.keys() & storage.keys()
    opaque = first["preference_key"]
    assert len(opaque) == 32 and first["email"] not in str(storage)
    assert storage[f"classbridge:{opaque}:student-calendar-view"] == "week"
    assert storage[f"classbridge:{opaque}:announcement-read"] == version
    assert first["csrf_token"] not in str(storage)

    for email, mode in (("second-prefs@test.ac.kr", "false"), (first["email"], "true")):
        page.locator("#menu-btn").click()
        page.get_by_role("button", name="로그아웃", exact=True).click()
        page.get_by_label("이메일").fill(email)
        page.get_by_role("button", name="개발용 로그인").click()
        expect(calendar).to_have_attribute("aria-pressed", mode)
        updated = s.ctx.request.get(base + "/api/me").json()
        assert (updated["preference_key"] == opaque) == (email == first["email"])
    s.close()


def test_calendar_works_when_browser_blocks_persistent_storage(server, browser):  # noqa: F811
    base, _ = server
    s = Session(browser, base, "blocked-prefs@test.ac.kr", MOBILE, service_workers="block")
    s.page.add_init_script("""Object.defineProperty(window, "localStorage", {
        get() { throw new DOMException("Persistence blocked", "SecurityError"); }
    })""")
    s.page.reload()
    calendar = s.page.get_by_role("button", name="달력형", exact=True)
    expect(calendar).to_have_attribute("aria-pressed", "false")
    calendar.click()
    expect(calendar).to_have_attribute("aria-pressed", "true")
    s.page.reload()
    expect(calendar).to_have_attribute("aria-pressed", "false")
    s.close()
