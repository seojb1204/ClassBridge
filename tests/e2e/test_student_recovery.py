"""Exercise server cutoffs, longer booking windows, lost seats and failed reloads."""
import os
from datetime import timedelta

import pytest
from playwright.sync_api import expect

from tests.conftest import future_day
from tests.e2e.quality_helpers import capture, request
from tests.e2e.test_e2e import MOBILE, PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def test_first_available_respects_real_window_and_recovers_after_failed_request(server, browser):  # noqa: F811
    base, _ = server
    admin = Session(browser, base, "admin@test.ac.kr", PC, service_workers="block")
    day = future_day(72)
    slots = request(admin, "POST", "/api/slots", {
        "start_date": str(day), "start_time": "11:00", "end_time": "12:00", "duration_minutes": 30,
    })["slot_ids"]
    request(admin, "PUT", "/api/admin/settings", {"booking_window_days": 80})
    try:
        s = Session(browser, base, "long-window@example.test", MOBILE, service_workers="block")
        page = s.page
        expect(page.locator(f'.slot.open[data-slot-id="{slots[0]}"]')).to_be_visible()
        # Age out the 15-second calendar cache before simulating a transport failure.
        page.clock.install()
        page.clock.fast_forward(16000)
        page.route("**/api/bookings/mine", lambda route: route.abort(), times=1)
        page.get_by_role("button", name="다음 주", exact=True).click()
        expect(page.locator(".refresh-status")).to_contain_text("최신 예약 현황")
        page.get_by_role("button", name="다시 시도").click()
        expect(page.get_by_role("alert")).to_have_count(0)
        page.get_by_role("button", name="이전 주", exact=True).click()
        page.get_by_role("tab", name=f"{day.month}월 {day.day}일", exact=False).click()
        expect(page.locator(f'.slot.open[data-slot-id="{slots[0]}"]')).to_be_enabled()
        assert all("ERR_FAILED" in error for error in s.errors), s.errors
        s.errors.clear()
        s.close()
    finally:
        request(admin, "PUT", "/api/admin/settings", {"booking_window_days": 30})
        admin.close()


def test_cutoff_keeps_receipt_and_calendar_download_but_stops_student_actions(server, browser):  # noqa: F811
    base, _ = server
    admin = Session(browser, base, "admin@test.ac.kr", PC)
    s = Session(browser, base, "closed@example.test", MOBILE)
    slots = request(admin, "POST", "/api/slots", {
        "start_date": str(future_day(1)), "start_time": "00:00", "end_time": "00:30", "duration_minutes": 30,
    })["slot_ids"]
    uid = request(s, "GET", "/api/me")["id"]
    request(admin, "POST", "/api/bookings", {"slot_id": slots[0], "student_id": uid})
    request(admin, "PUT", "/api/admin/settings", {"booking_deadline_minutes": 4320})
    try:
        s.go("/my-bookings")
        expect(s.page.locator(".booking-deadline")).to_contain_text("마감됨")
        expect(s.page.get_by_role("button", name="예약 취소", exact=True)).to_have_count(0)
        expect(s.page.get_by_role("link", name="취소 없이 시간 변경")).to_have_count(0)
        expect(s.page.get_by_role("button", name="내 달력에 추가")).to_be_visible()
        capture(s, "cutoff-receipt")
        s.page.reload()
        s.go("/booking")
        expect(s.page.locator(".booking-active")).to_contain_text("교수자에게 문의")
        expect(s.page.locator(".available-days")).to_have_count(0)
        expect(s.page.locator(".slot.open")).to_have_count(0)
        s.page.locator(".slot.mine").click()
        expect(s.page.get_by_role("dialog")).to_contain_text("마감됨")
        expect(s.page.get_by_role("dialog").get_by_role("button")).to_have_count(1)
        s.close()
    finally:
        request(admin, "PUT", "/api/admin/settings", {"booking_deadline_minutes": 30})
        admin.close()


def test_another_student_gets_the_last_seat_while_writing(server, browser):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, "prof@test.ac.kr", PC)
    day = future_day() + timedelta(weeks=1)
    a, b = request(staff, "POST", "/api/slots", {
        "start_date": str(day), "start_time": "14:00", "end_time": "15:00", "duration_minutes": 30,
    })["slot_ids"]
    winner = Session(browser, base, "first@example.test", MOBILE)
    s = Session(browser, base, "second@example.test", {"width": 360, "height": 640})
    for account in (winner, s):
        p = account.page
        p.locator(".other-available-days summary").click()
        p.locator(".available-days").get_by_role("button", name=f"{day.month}월 {day.day}일", exact=False).click()
        p.locator(f'.slot.open[data-slot-id="{a}"]').click()
    s.page.locator(".modal textarea").fill("작성하던 졸업 상담 내용")
    s.page.locator(".modal select").nth(0).select_option("2")
    winner.page.get_by_role("button", name="예약하기", exact=True).click()
    winner.toast("예약이 완료되었습니다.")
    s.page.get_by_role("button", name="예약하기", exact=True).click()
    s.toast("다른 학생이 먼저 예약했습니다")
    expect(s.page.locator(".booking-draft")).to_be_visible()
    assert request(s, "GET", "/api/bookings/mine") == []
    capture(s, "seat-lost")
    s.page.locator(".toast").first.click()
    s.page.locator(f'.slot.open[data-slot-id="{b}"]').click()
    expect(s.page.locator(".modal textarea")).to_have_value("작성하던 졸업 상담 내용")
    expect(s.page.locator(".modal select").nth(0)).to_have_value("2")
    s.page.get_by_role("button", name="예약하기", exact=True).click()
    s.toast("예약이 완료되었습니다.")
    expect(s.page.locator(".booking-draft")).to_have_count(0)
    assert request(s, "GET", "/api/bookings/mine")[0]["slot"]["id"] == b
    for storage in s.page.evaluate("[JSON.stringify(localStorage), JSON.stringify(sessionStorage)]"):
        assert "졸업 상담" not in storage
    for account in (staff, winner, s):
        account.close()
