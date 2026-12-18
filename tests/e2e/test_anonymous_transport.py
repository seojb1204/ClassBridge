"""Do not send text or a receipt capability when cookie separation fails."""
import os

import pytest
from playwright.sync_api import expect

from tests.e2e.quality_helpers import capture
from tests.e2e.test_e2e import MOBILE, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def test_writer_keeps_text_if_the_receipt_is_missing_or_the_reply_stalls(server, browser):  # noqa: F811
    base, _ = server
    page = browser.new_page(viewport=MOBILE, service_workers="block")
    page.goto(base + "/static/suggest.html#write")
    page.get_by_label("제목").fill("테스트 제목")
    page.get_by_label("비밀번호").fill("039182")
    page.get_by_label("비밀글 설정").check()
    text = page.get_by_label("내용", exact=True)
    publish = page.get_by_role("button", name="등록", exact=True)
    text.fill("수업 자료 요청")
    page.clock.install()
    api = base + "/api/suggestions/anonymous"
    writes = []
    page.on("request", lambda r: writes.append(r.method) if r.url == api else None)
    page.route(api, lambda route: route.fulfill(json={"ok": True}), times=1)
    publish.click()
    expect(page.get_by_role("alert")).to_contain_text("결과를 확인하지 못했습니다")
    page.get_by_role("alert").click()
    page.route(api, lambda route: None, times=1)
    with page.expect_request(api):
        publish.click()
    page.clock.fast_forward(20_100)
    expect(page.get_by_role("alert")).to_contain_text("결과를 확인하지 못했습니다")
    expect(page.get_by_role("link", name="내 건의 확인")).to_have_count(0)
    expect(text).to_have_value("수업 자료 요청")
    expect(publish).to_be_enabled()
    assert writes == ["POST", "POST"]
    page.context.close()


def test_credential_change_while_writing_requires_explicit_logout_before_private_send(server, browser):  # noqa: F811
    base, _ = server
    s = Session(browser, base, "student-transport@example.test", MOBILE, service_workers="block")
    page = s.page
    checks, sent = [], []

    def simulate_browser(route):
        assert not route.request.post_data and "x-anonymous-check" in route.request.headers
        checks.append(route.request.method)
        route.fulfill(json={"suggestions": True, "private_suggestions_ready": len(checks) != 3})

    page.route("**/api/auth/config", simulate_browser)
    page.on("request", lambda r: sent.append(r) if r.method == "POST" and "/api/suggestions" in r.url else None)
    other = s.ctx.new_page()
    other.goto(base + "/#/my-bookings")
    other.locator("body[data-ready='/my-bookings']").wait_for()
    page.get_by_role("button", name="더보기 메뉴", exact=True).click()
    link = page.get_by_role("link", name="익명 건의함", exact=True)
    link.click()
    dialog = page.get_by_role("dialog", name="익명 건의함")
    expect(dialog).to_contain_text("로그인 정보는 건의에 포함되지 않습니다.")
    capture(s, "student-board-confirm")
    dialog.get_by_role("button", name="돌아가기").click()
    expect(dialog).to_have_count(0)
    assert not checks and not sent
    page.get_by_role("button", name="더보기 메뉴").click()
    link.click()
    dialog.get_by_role("button", name="계속하기").click()
    page.get_by_role("link", name="건의 작성").click()
    page.get_by_label("제목").fill("테스트 제목")
    page.get_by_label("비밀번호").fill("039182")
    page.get_by_label("비밀글 설정").check()
    entry = page.get_by_label("내용", exact=True)
    draft = "신청 시간을 점심 전후로도 열어 주세요"
    entry.fill(draft)
    submit = page.get_by_role("button", name="등록", exact=True)
    submit.click()
    expect(page.get_by_role("alert")).to_contain_text("로그인 정보")
    assert not sent and len(checks) == 3 and s.ctx.request.get(base + "/api/me").status == 200
    assert draft not in page.evaluate("JSON.stringify([localStorage,sessionStorage])")
    capture(s, "anonymous-check")
    expect(entry).to_have_value(draft)
    assert page.get_by_label("비밀글 설정").is_checked()
    assert not sent
    submit.click()
    expect(page.get_by_role("heading", name="건의 접수 완료")).to_be_visible()
    assert len(sent) == 1 and sent[0].url == base + "/api/suggestions/anonymous"
    assert not {"cookie", "x-csrf-token"} & sent[0].all_headers().keys()
    assert sent[0].post_data_json["is_public"] is False
    assert s.ctx.request.get(base + "/api/me").status == 200
    s.close()


def test_desktop_board_keyboard(server, browser):  # noqa: F811
    base, _ = server
    s = Session(browser, base, "student-desktop@example.test", {"width": 1366, "height": 850})
    page = s.page
    link = page.get_by_role("link", name="익명 건의함", exact=True)
    link.press("Enter")
    dialog = page.get_by_role("dialog", name="익명 건의함")
    expect(dialog).to_contain_text("로그아웃 후 메인 화면")
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(link).to_be_focused()
    link.click()
    dialog.get_by_role("button", name="계속하기").click()
    expect(page.get_by_role("link", name="건의 작성")).to_be_visible()
    assert page.evaluate("document.referrer") == ""
    assert s.ctx.request.get(base + "/api/me").status == 200
    s.close()


def test_cookie_probe_blocks_receipt_without_forwarding_the_link_or_loading_an_account(server, browser):  # noqa: F811
    base, _ = server
    ctx = browser.new_context(viewport=MOBILE, service_workers="block")
    try:
        page = ctx.new_page()
        urls = []
        page.on("request", lambda r: urls.append(r.url))
        page.route("**/api/auth/config", lambda r: r.fulfill(json={"suggestions": True,
                                                                    "private_suggestions_ready": False}))
        page.goto(base + "/static/suggest.html#receipt=" + "a" * 43)
        expect(page.get_by_role("alert")).to_contain_text("로그인 정보")
        assert all("a" * 43 not in url and not url.endswith(("/api/me", "/api/suggestions/receipt")) for url in urls)
    finally:
        ctx.close()
