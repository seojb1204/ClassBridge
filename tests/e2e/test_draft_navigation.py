"""Leaving a survey by accident must neither save nor silently erase work."""
import os
import re

import pytest
from playwright.sync_api import expect

from tests.e2e.quality_helpers import capture, request
from tests.e2e.test_e2e import MOBILE, PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def test_survey_editor_stays_on_back_cancel_saves_and_disposes_guard(server, browser):  # noqa: F811
    base, _ = server
    prof = Session(browser, base, "prof@test.ac.kr", MOBILE, service_workers="block")
    prior = request(prof, "GET", "/api/surveys")
    page = prof.page
    prof.go("/surveys")
    prof.go("/surveys/edit/new")
    dialogs = []

    def stay(d):
        dialogs.append(d.message)
        d.dismiss()

    page.on("dialog", stay)
    sign = page.get_by_text("저장 전", exact=True)
    title = page.locator(".title-input")
    title.fill("가상 작성자에게 중요한 설문")
    page.locator(".add-q").click()
    page.locator(".q-title").fill("상담 가능한 시간을 알려주세요")
    page.locator("#mobile-tabs a").first.click()
    expect(title).to_have_value("가상 작성자에게 중요한 설문", timeout=2000)
    expect(sign).to_be_visible()
    assert len(dialogs) == 1 and "저장하지 않은 설문" in dialogs[0]
    expect(page).to_have_url(base + "/#/surveys/edit/new")
    page.get_by_role("button", name="미리보기", exact=True).click()
    expect(sign).to_be_visible()
    page.go_back()
    expect(page).to_have_url(base + "/#/surveys/edit/new")
    expect(page.locator(".preview-banner")).to_be_visible()
    page.get_by_role("button", name="편집으로", exact=True).click()
    assert len(dialogs) == 2
    assert request(prof, "GET", "/api/surveys") == prior
    for storage in page.evaluate("[JSON.stringify(localStorage),JSON.stringify(sessionStorage)]"):
        assert "가상 작성자" not in storage
    capture(prof, "survey-unsaved")
    bottom_save = page.get_by_role("button", name="입력한 내용 저장")
    bottom_save.scroll_into_view_if_needed()
    assert bottom_save.bounding_box()["height"] >= 44
    capture(prof, "survey-bottom")
    bottom_save.click()
    page.wait_for_url(re.compile(r".*/surveys/edit/\d+$"))
    expect(sign).to_be_hidden()
    page.get_by_role("button", name="1번 문항 삭제", exact=True).click()
    expect(sign).to_be_visible()
    page.get_by_role("button", name="삭제 되돌리기").click()
    expect(sign).to_be_hidden()
    page.locator("#mobile-tabs a").first.click()
    expect(page.locator("body")).to_have_attribute("data-ready", "/slots")
    assert len(dialogs) == 2
    prof.close()


def test_discard_is_explicit_and_logout_is_never_blocked_by_an_editor(server, browser):  # noqa: F811
    base, _ = server
    prof = Session(browser, base, "prof@test.ac.kr", PC, service_workers="block")
    page = prof.page
    prof.go("/surveys/edit/new")
    page.locator(".add-q").click()
    decisions = []

    def agree(d):
        decisions.append(d.type)
        d.accept()

    page.on("dialog", agree)
    page.locator(".brand").click()
    expect(page.locator("body")).to_have_attribute("data-ready", "/slots")
    assert decisions == ["confirm"]
    prof.go("/surveys/edit/new")
    page.locator(".title-input").fill("세션 종료 시 사라져야 할 설문")
    other = prof.ctx.new_page()
    other.goto(base)
    other.get_by_role("button", name="로그아웃", exact=True).click()
    expect(page.locator(".login-box")).to_be_visible()
    assert decisions == ["confirm"]
    expect(page.locator("body")).not_to_contain_text("세션 종료 시")
    prof.close()


def test_unsent_answers_are_protected_and_confirmation_ends_after_submission(server, browser):  # noqa: F811
    base, _ = server
    prof = Session(browser, base, "prof@test.ac.kr", PC, service_workers="block")
    item = request(prof, "POST", "/api/surveys", {"title": "의견 설문", "questions": [
        {"qtype": "scale5", "title": "만족도"}, {"qtype": "long", "title": "다른 의견"},
    ]})
    request(prof, "POST", f"/api/surveys/{item['id']}/publish")
    s = Session(browser, base, "careful@test.ac.kr", MOBILE, service_workers="block")
    s.go(f"/surveys/take/{item['id']}")
    p = s.page
    prompts = []

    def stay(d):
        prompts.append(d.message)
        d.dismiss()

    p.on("dialog", stay)
    p.get_by_role("radio").first.check()
    p.locator(".brand").click()
    assert len(prompts) == 1
    expect(p.locator(".survey-form")).to_be_visible()
    p.get_by_role("button", name="선택 해제").click()
    p.locator(".brand").click()
    expect(p.locator("body")).to_have_attribute("data-ready", "/booking")
    assert len(prompts) == 1
    s.go(f"/surveys/take/{item['id']}")
    p.locator("textarea").fill("아직 작성 중인 답변")
    p.locator(".brand").click()
    expect(p.locator("textarea")).to_have_value("아직 작성 중인 답변")
    p.route("**/api/surveys/*/responses", lambda r: r.fulfill(json={}), times=1)
    p.get_by_role("button", name="제출", exact=True).click()
    expect(p.get_by_role("alert")).to_contain_text("접수 여부를 확인하지 못했습니다")
    expect(p.locator("textarea")).to_have_value("아직 작성 중인 답변")
    p.get_by_role("alert").click()
    p.get_by_role("button", name="제출", exact=True).click()
    expect(p.locator(".notice.success")).to_be_visible()
    p.get_by_role("link", name="설문 목록", exact=True).click()
    expect(p.locator("body")).to_have_attribute("data-ready", "/surveys")
    assert len(prompts) == 2
    s.close()
    prof.close()


def test_editing_a_published_survey_requires_explicit_discard_before_close_or_copy(server, browser):  # noqa: F811
    base, _ = server
    prof = Session(browser, base, "prof@test.ac.kr", PC, service_workers="block")
    item = request(prof, "POST", "/api/surveys", {"title": "최초 설문", "questions": [
        {"qtype": "long", "title": "개선 의견"},
    ]})
    path = f"/api/surveys/{item['id']}"
    request(prof, "POST", path + "/publish")
    prof.go(f"/surveys/edit/{item['id']}")
    p = prof.page
    title = p.locator(".title-input")
    title.fill("수정 중인 제목")
    for label in ("설문 종료", "복제(새 버전)"):
        p.get_by_role("button", name=label, exact=True).click()
        dialog = p.get_by_role("dialog")
        expect(dialog).to_contain_text("저장하지 않은 변경 사항")
        dialog.get_by_role("button", name="취소", exact=True).click()
        expect(title).to_have_value("수정 중인 제목")
    assert request(prof, "GET", path)["status"] == "published"
    p.get_by_role("button", name="복제(새 버전)").click()
    p.get_by_role("dialog").get_by_role("button", name="저장된 설문 복제").click()
    expect(p).not_to_have_url(base + f"/#/surveys/edit/{item['id']}")
    expect(p.get_by_role("button", name="초안 저장")).to_be_visible()
    assert "최초 설문" in title.input_value() and "수정 중인 제목" not in title.input_value()
    prof.close()
