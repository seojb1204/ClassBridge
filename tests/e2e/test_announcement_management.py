"""A real draft, publication, receipt, concurrent edit and withdrawal."""
import os

import pytest
from playwright.sync_api import expect

from tests.e2e.quality_helpers import capture, request
from tests.e2e.test_e2e import MOBILE, PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def test_announcement_from_staff_menu_to_student_and_back(server, browser):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, "prof@test.ac.kr", MOBILE, service_workers="block")
    admin = Session(browser, base, "admin@test.ac.kr", PC, service_workers="block")
    student = Session(browser, base, "notice@example.test", MOBILE, service_workers="block")
    p = staff.page
    # The minimal calendar and default registration tab need no hidden panel or student directory.
    urls = []
    p.on("request", lambda r: urls.append(r.url))
    p.reload()
    staff.go("/slots")
    p.get_by_role("link", name="+ 일정 등록").click()
    expect(p.get_by_role("dialog", name="일정 등록")).to_be_visible()
    p.keyboard.press("Escape")
    expect(p.get_by_role("dialog")).to_have_count(0)
    assert not any(url.endswith(("/api/students", "/api/announcement", "/api/slots/available-days")) for url in urls)
    p.get_by_role("button", name="더보기 메뉴").click()
    p.locator("#nav").get_by_role("link", name="예약 공지 관리", exact=True).click()
    expect(p.get_by_role("heading", name="예약 공지 관리")).to_be_visible()
    p.get_by_label("공지 제목", exact=True).fill("상담 전 준비 안내")
    p.get_by_label("공지 내용", exact=True).fill("상담 장소는 미래관 205호입니다.\n궁금한 점을 적어 오세요.")
    p.get_by_role("button", name="숨김으로 저장").click()
    expect(p.locator(".save-status")).to_have_text("공지를 숨김 상태로 저장했습니다.")
    assert request(student, "GET", "/api/announcement")["announcement"] is None
    admin.page.locator("#nav summary").filter(has_text="예약 관리").click()
    admin.page.locator("#nav").get_by_role("link", name="예약 공지 관리").click()
    expect(admin.page.get_by_label("공지 제목", exact=True)).to_have_value("상담 전 준비 안내")
    p.get_by_label("공개 상태").select_option("true")
    p.get_by_role("button", name="공지 게시", exact=True).click()
    expect(p.locator(".save-status")).to_have_text("공지를 게시했습니다.")
    expect(p.locator(".page-head .badge")).to_have_text("게시 중")
    capture(staff, "notice-mobile")
    view = student.page
    view.reload()
    expect(view.locator("#nav [href='#/announcement']")).to_have_count(0)
    notice = view.locator(".announcement-panel")
    expect(notice.get_by_text("새 공지")).to_be_visible()
    notice.locator("summary").click()
    expect(notice.get_by_text("새 공지")).to_be_hidden()
    expect(notice.locator(".announcement-body")).to_contain_text("미래관")
    view.reload()
    expect(notice).to_be_visible()
    expect(notice.get_by_text("새 공지")).to_be_hidden()
    admin.page.get_by_label("공지 제목", exact=True).fill("장소 변경 안내")
    admin.page.get_by_label("공개 상태").select_option("true")
    admin.page.get_by_role("button", name="공지 게시").click()
    expect(admin.page.get_by_role("alert")).to_contain_text("먼저 저장")
    capture(admin, "notice-conflict")
    admin.page.get_by_role("button", name="최신 공지 확인 후 편집 계속").click()
    admin.page.get_by_label("공지 내용", exact=True).fill("이번 주 상담 장소는 미래관 206호입니다.")
    admin.page.get_by_role("button", name="공지 게시").click()
    expect(admin.page.locator(".save-status")).to_have_text("공지를 게시했습니다.")
    capture(admin, "notice-editor")
    view.reload()
    expect(notice.get_by_text("새 공지")).to_be_visible()
    expect(notice.get_by_text("장소 변경 안내")).to_be_visible()
    capture(student, "notice-unread")
    notice.locator("summary").click()
    expect(notice.locator(".announcement-body")).to_contain_text("206호")
    admin.page.get_by_label("공개 상태").select_option("false")
    admin.page.get_by_role("button", name="숨김으로 저장").click()
    expect(admin.page.locator(".save-status")).to_have_text("공지를 숨김 상태로 저장했습니다.")
    view.reload()
    student.go("/booking")
    expect(view.locator(".announcement-panel")).to_have_count(0)
    for session in (staff, admin, student):
        session.close()
