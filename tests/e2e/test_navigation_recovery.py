"""Route recovery and privacy for direct links in the installed web app."""
import os
from types import SimpleNamespace

import pytest
from playwright.sync_api import expect

from tests.e2e.quality_helpers import capture, request
from tests.e2e.test_e2e import MOBILE, PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def test_incomplete_survey_link_has_safe_recovery_without_a_session_lookup(server, browser):  # noqa: F811
    base, _ = server
    ctx = browser.new_context(viewport={"width": 360, "height": 640}, service_workers="block")
    page = ctx.new_page()
    loaded = []
    page.on("request", lambda r: loaded.append(r.url) if "/api/" in r.url else None)
    page.goto(base + "/#/surveys/public/incomplete")
    expect(page.get_by_role("alert")).to_contain_text("설문 링크", timeout=2500)
    assert not loaded
    capture(SimpleNamespace(page=page), "invalid-survey")
    page.get_by_role("link", name="첫 화면으로").click()
    expect(page.get_by_role("button", name="개발용 로그인")).to_be_visible()
    ctx.close()


def test_malformed_route_cannot_leave_a_blank_screen_or_request_the_wrong_data(server, browser):  # noqa: F811
    base, _ = server
    s = Session(browser, base, "lost@example.test", MOBILE, service_workers="block")
    page = s.page
    reads = []
    page.on("request", lambda r: reads.append(r.url) if "/api/surveys/" in r.url else None)
    for route in ("/surveys/take/%E0", "/surveys/take/99999999999999999", "/surveys/take/a%2Fb",
                  "/surveys/take/0", "/misspelled"):
        page.goto(base + "/#" + route)
        expect(page.get_by_role("alert")).to_contain_text("화면을 찾을 수 없습니다", timeout=2500)
        expect(page.locator("main")).to_be_focused()
        assert not reads
        page.get_by_role("link", name="첫 화면으로").click()
        expect(page.locator("body")).to_have_attribute("data-ready", "/booking")
    page.goto(base + "/#/admin/users")
    expect(page.get_by_role("alert")).to_have_text("접근 권한이 없는 화면입니다.")
    expect(page.locator("body")).to_have_attribute("data-ready", "/admin/users")
    page.get_by_role("link", name="첫 화면으로").click()
    expect(page.locator("body")).to_have_attribute("data-ready", "/booking")
    s.close()


def test_nested_route_title_and_skip_link_do_not_capture_draft_text(server, browser):  # noqa: F811
    base, _ = server
    prof = Session(browser, base, "prof@test.ac.kr", PC, service_workers="block")
    prof.go("/surveys/edit/new")
    p = prof.page
    p.locator(".title-input").fill("제목에 포함된 개인 정보 예시")
    p.locator(".skip-link").focus()
    p.keyboard.press("Enter")
    expect(p.locator("main")).to_be_focused()
    expect(p.locator(".title-input")).to_have_value("제목에 포함된 개인 정보 예시")
    expect(p).to_have_title("설문 편집 · ClassBridge")
    expect(p.locator("#nav [aria-current=page]")).to_have_attribute("href", "#/surveys")
    item = request(prof, "POST", "/api/surveys", {"title": "테스트", "questions": [
        {"qtype": "long", "title": "선택 문항"},
    ]})
    request(prof, "POST", f"/api/surveys/{item['id']}/publish")
    s = Session(browser, base, "navigation@example.test", MOBILE, service_workers="block")
    s.go(f"/surveys/take/{item['id']}")
    expect(s.page.locator("#mobile-tabs [aria-current=page]")).to_have_attribute("href", "#/surveys")
    expect(s.page).to_have_title("설문 참여 · ClassBridge")
    s.page.locator(".brand").click()
    expect(s.page.locator("body")).to_have_attribute("data-ready", "/booking")
    s.page.go_back()
    expect(s.page.locator("body")).to_have_attribute("data-ready", f"/surveys/take/{item['id']}")
    prof.close()
    s.close()
