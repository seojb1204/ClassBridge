"""The first skipped date must not steal focus or alter the existing reservation."""
import os
from datetime import timedelta

import pytest
from playwright.sync_api import expect

from tests.conftest import future_day
from tests.e2e.quality_helpers import capture, request
from tests.e2e.test_e2e import MOBILE, PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def test_preview_skip_booked_first_week_and_keep_its_booking(server, browser):  # noqa: F811
    base, _ = server
    admin = Session(browser, base, "admin@test.ac.kr", PC)
    s = Session(browser, base, "prof@test.ac.kr", {"width": 360, "height": 640})
    day = future_day(2)
    second = day + timedelta(weeks=1)
    request(admin, "PUT", "/api/admin/settings", {"default_break_minutes": 10})
    b = request(admin, "POST", "/api/bookings", {
        "applicant_name": "가상학생 한결", "start_at": f"{day}T10:00:00+09:00", "end_at": f"{day}T10:30:00+09:00",
    })
    p = s.page
    p.get_by_role("link", name="+ 일정 등록").click()
    form = p.locator(".grid-form")
    form.get_by_label("날짜(시작일)", exact=True).fill(str(day))
    form.get_by_label("종료", exact=True).fill("11:00")
    form.get_by_label("1회 시간(분)", exact=True).fill("20")
    expect(form.get_by_label("휴식(분)", exact=True)).to_have_value("10")
    form.get_by_label("반복 방식", exact=True).select_option("weekly")
    form.get_by_label("총 몇 주", exact=True).fill("3")
    preview = form.get_by_role("button", name="등록 미리보기")
    preview.click()
    dialog = p.get_by_role("dialog", name="상담 시간 등록 미리보기")
    expect(dialog).to_contain_text("예약된 상담 1건")
    expect(dialog.get_by_role("button", name="미예약 상담 교체·등록")).to_have_count(0)
    dialog.get_by_role("button", name="돌아가기").click()
    form.locator(".repeat-dates summary").click()
    form.get_by_label(f"{day} 제외", exact=True).check()
    expect(form.locator(".repeat-dates summary")).to_contain_text("1일 제외, 2일 등록")
    capture(s, "skip-week")
    preview.click()
    expect(dialog).to_contain_text("생성할 새 상담 4건")
    expect(dialog).to_contain_text("등록에서 제외")
    expect(dialog.locator(".preview-times h3")).to_contain_text(str(second))
    expect(dialog.locator(".preview-times")).to_contain_text("10:30 ~ 10:50")
    expect(dialog.locator(".preview-times li").last).to_be_in_viewport(ratio=1)
    confirm = dialog.get_by_role("button", name="등록 확정")
    expect(confirm).to_be_in_viewport(ratio=1)
    capture(s, "skip-preview")
    confirm.click()
    s.toast("4개 등록")
    expect(p.get_by_role("dialog")).to_have_count(0)
    expect(p.locator(".slot.open")).to_have_count(2)
    bookings = request(admin, "GET", "/api/bookings")
    assert len(bookings) == 1 and bookings[0]["id"] == b["id"] and bookings[0]["status"] == "booked"
    original = request(admin, "GET", f"/api/slots?start={day}&days=1")
    assert len(original) == 1 and original[0]["remaining"] == 0
    s.close()
    admin.close()


def test_lecture_exclusions_in_weekly_registration(server, browser):  # noqa: F811
    base, _ = server
    s = Session(browser, base, "prof@test.ac.kr", MOBILE)
    p = s.page
    day = future_day(5)
    p.get_by_role("link", name="+ 일정 등록").click()
    p.get_by_role("button", name="강의", exact=True).click()
    form = p.locator(".lecture-create-form")
    form.get_by_label("날짜", exact=True).fill(str(day))
    form.get_by_label("강의명", exact=True).fill("가상 강의")
    form.get_by_label("같은 요일로 총 몇 주").fill("3")
    form.locator(".repeat-dates summary").click()
    form.get_by_label(f"{day + timedelta(weeks=1)} 제외", exact=True).check()
    form.get_by_role("button", name="강의 저장").click()
    expect(p.locator(".slot.lecture")).to_have_count(1)
    rows = request(s, "GET", f"/api/lectures?start={day}&days=21")
    assert len(rows) == 2
    assert all(row["title"] == "가상 강의" for row in rows)
    assert request(s, "GET", f"/api/lectures?start={day + timedelta(weeks=1)}&days=1") == []
    s.close()
