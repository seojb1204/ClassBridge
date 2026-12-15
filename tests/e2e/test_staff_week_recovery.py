"""A stale timetable must not remain interactive after a failed move to another week."""
import os
from datetime import timedelta

import pytest
from playwright.sync_api import expect

from tests.conftest import future_day
from tests.e2e.quality_helpers import capture, go_to_day, request
from tests.e2e.test_e2e import PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")
SMALL = {"width": 360, "height": 640}


def create(staff, student, day):
    sid = request(staff, "POST", "/api/slots", {
        "start_date": str(day), "start_time": "10:00", "end_time": "10:30", "duration_minutes": 30,
    })["slot_ids"][0]
    request(student, "POST", "/api/bookings", {"slot_id": sid, "applicant_name": "가상학생 해솔"})
    return sid


def block_week(page, monday):
    # A fresh request after the 15s prefetch lifetime. A 200 with broken JSON
    # represents a connection interrupted before the final bytes arrive.
    page.wait_for_load_state("networkidle")
    page.clock.install()
    page.clock.fast_forward(16000)
    path = f"**/api/bookings?start={monday}&days=7"
    held = []
    page.route(path, lambda r: held.append(r), times=1)
    with page.expect_request(path, timeout=4000):
        page.get_by_role("button", name="다음 주", exact=True).click()
    expect(page.locator(".week-wrap")).to_be_visible()
    return held


def fail(route):
    route.fulfill(status=200, content_type="application/json", body='[{"id":')


@pytest.mark.parametrize("inbox", [False, True])
def test_retry_or_reconnect_returns_to_the_requested_week(server, browser, inbox):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, "prof@test.ac.kr", PC if inbox else SMALL, service_workers="block")
    student = Session(browser, base, f"weekly-{int(inbox)}@example.test", PC)
    day = future_day(17 if inbox else 3)
    monday = day - timedelta(days=day.weekday())
    target = monday + timedelta(days=7)
    sid = create(staff, student, day)
    page = staff.page
    if inbox:
        entry = request(staff, "GET", "/api/inbox")["items"][0]
        staff.go(f"/inbox/{entry['id']}")
        page.get_by_role("dialog").get_by_role("button", name="닫기").click()
    else:
        go_to_day(staff, day)
    expect(page.locator(".week-wrap")).to_have_attribute("data-week-start", str(monday))
    event = page.locator(f'.slot[data-slot-id="{sid}"]')
    expect(event).to_be_visible()
    held = block_week(page, target)
    blocked = event.is_disabled()
    fail(held[0])
    alert = page.locator("#view .refresh-status[role=alert]")
    expect(alert).to_contain_text("시간표", timeout=2000)
    assert blocked
    expect(event).to_have_count(0)
    # A closed global inbox menu has its own notification history, independent
    # of this week's timetable. No old name may be visible or in the view.
    expect(page.get_by_text("가상학생 해솔").filter(visible=True)).to_have_count(0)
    expect(page.locator("#view")).not_to_contain_text("가상학생 해솔")
    assert page.get_by_text("가상학생 해솔").evaluate_all(
        "els => els.every(el => el.closest('.inbox-popover[hidden]'))"
    )
    capture(staff, "unavailable-week")
    if inbox:
        page.evaluate("dispatchEvent(new Event('online'))")
    else:
        alert.get_by_role("button", name="다시 시도", exact=True).click()
    expect(page.locator(".week-wrap")).to_have_attribute("data-week-start", str(target))
    expect(alert).to_have_count(0)
    page.get_by_role("button", name="이전 주", exact=True).click()
    expect(event).to_be_enabled()
    event.click()
    expect(page.get_by_role("dialog")).to_be_visible()
    page.keyboard.press("Escape")
    staff.close()
    student.close()


def test_late_failure_cannot_replace_a_newer_week_or_the_booking_list(server, browser):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, "admin@test.ac.kr", PC, service_workers="block")
    page = staff.page
    day = future_day(37)
    go_to_day(staff, day)
    monday = day - timedelta(days=day.weekday())
    delayed = block_week(page, monday + timedelta(days=7))
    page.get_by_role("button", name="이전 주", exact=True).click()
    expect(page.locator(".week-wrap")).to_have_attribute("data-week-start", str(monday - timedelta(days=7)))
    fail(delayed[0])
    page.wait_for_load_state("networkidle")
    expect(page.locator(".week-wrap")).to_have_attribute("data-week-start", str(monday - timedelta(days=7)))
    expect(page.locator("#view [role=alert]")).to_have_count(0)
    staff.go("/bookings")
    expect(page.get_by_role("region", name="예약 목록")).to_be_visible()
    staff.close()
