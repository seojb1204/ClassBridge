"""Hold the preview response across edits and route changes. No simulated booking success."""
import os

import pytest
from playwright.sync_api import expect

from tests.conftest import future_day
from tests.e2e.quality_helpers import capture, request
from tests.e2e.test_e2e import PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def hold_preview(page):
    held = []
    page.route("**/api/slots/preview", lambda r: held.append((r, r.fetch())), times=1)
    with page.expect_request("**/api/slots/preview"):
        page.get_by_role("button", name="등록 미리보기").click()
    # A second browser operation yields to the route handler.
    expect(page.locator(".grid-form [type=submit]")).to_be_disabled()
    return held


def release_preview(page, held):
    route, response = held.pop()
    assert response.status == 200
    with page.expect_response("**/api/slots/preview") as arrived:
        route.fulfill(response=response)
    arrived.value.finished()
    page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")


def test_edited_preview_cannot_save_a_different_location(server, browser):  # noqa: F811
    base, _ = server
    prof = Session(browser, base, "prof@test.ac.kr", {"width": 360, "height": 640}, service_workers="block")
    page = prof.page
    page.get_by_role("link", name="+ 일정 등록").click()
    form = page.locator(".grid-form")
    day = str(future_day(27))
    form.get_by_label("날짜(시작일)", exact=True).fill(day)
    form.get_by_label("유형", exact=True).select_option("group")
    form.get_by_label("정원", exact=True).fill("4")
    location = form.get_by_label("장소", exact=True)
    location.fill("기존 강의실")
    held = hold_preview(page)
    location.fill("새 상담실")
    release_preview(page, held)
    dialog = page.get_by_role("dialog", name="상담 시간 등록 미리보기")
    expect(dialog).to_have_count(0)
    expect(form.get_by_role("status").filter(has_text="입력이 바뀌어")).to_be_visible()
    assert request(prof, "GET", f"/api/slots?start={day}&days=1") == []
    page.get_by_role("button", name="등록 미리보기").click()
    expect(dialog).to_contain_text("새 상담실")
    expect(dialog).to_contain_text("단체 상담 · 정원 4명")
    capture(prof, "fresh-preview")
    # Back returns to the filled form before leaving registration.
    page.go_back()
    expect(dialog).to_have_count(0)
    expect(location).to_have_value("새 상담실")
    expect(form.get_by_label("정원", exact=True)).to_have_value("4")
    page.get_by_role("button", name="등록 미리보기").click()
    dialog.get_by_role("button", name="등록 확정").click()
    prof.toast("4개 등록")
    rows = request(prof, "GET", f"/api/slots?start={day}&days=1")
    assert len(rows) == 4 and all(r["location"] == "새 상담실" and r["capacity"] == 4 for r in rows)
    prof.close()


def test_late_preview_never_opens_over_another_page(server, browser):  # noqa: F811
    base, _ = server
    s = Session(browser, base, "prof@test.ac.kr", PC, service_workers="block")
    page = s.page
    page.get_by_role("link", name="+ 일정 등록").click()
    held = hold_preview(page)
    page.go_back()
    page.locator('body[data-ready="/slots"]').wait_for()
    release_preview(page, held)
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(page.get_by_role("link", name="+ 일정 등록")).to_be_visible()
    s.close()


def test_sentence_enter_applies_once_and_a_later_edit_needs_review(server, browser):  # noqa: F811
    base, _ = server
    s = Session(browser, base, "prof@test.ac.kr", PC, service_workers="block")
    page = s.page
    page.get_by_role("link", name="+ 일정 등록").click()
    form = page.locator(".grid-form")
    day = str(future_day(42))
    sentence = form.get_by_label("한 문장으로 입력", exact=True)
    updated = f"{day} 2시~5시 30분씩 장소 304호"
    sentence.fill(updated)
    sentence.press("Enter")
    expect(form.get_by_label("장소", exact=True)).to_have_value("304호")
    expect(form.get_by_label("시작", exact=True)).to_have_value("14:00")
    sentence.fill(updated.replace("304호", "305호"))
    form.get_by_role("button", name="등록 미리보기").click()
    expect(form).to_contain_text("입력한 문장을 적용하거나")
    expect(page.locator(".modal")).to_have_count(0)
    sentence.press("Enter")
    form.get_by_role("button", name="등록 미리보기").click()
    dialog = page.get_by_role("dialog", name="상담 시간 등록 미리보기")
    expect(dialog).to_contain_text("305호")
    expect(dialog.locator(".preview-times li:visible")).to_have_count(4)
    dialog.get_by_text("나머지 2개 시간 보기").click()
    expect(dialog.locator(".preview-times li:visible")).to_have_count(6)
    page.keyboard.press("Escape")
    expect(form.get_by_role("button", name="등록 미리보기")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert request(s, "GET", f"/api/slots?start={day}&days=1") == []
    s.close()
