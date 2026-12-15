"""Real appointment screens, including mobile first visit and repeated actions."""
import os

import pytest
from playwright.sync_api import expect

from tests.conftest import future_day
from tests.e2e.quality_helpers import capture, request
from tests.e2e.test_e2e import PC, Session, browser, local_web_server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


@pytest.fixture
def server(tmp_path_factory):
    # If a checkout fails mid-way the next screen size still starts with free seats.
    yield from local_web_server(tmp_path_factory)


@pytest.fixture
def journey_slots(server, browser):  # noqa: F811
    base, _ = server
    prof = Session(browser, base, "prof@test.ac.kr", PC, service_workers="block")
    slots = request(prof, "POST", "/api/slots", {
        "start_date": str(future_day()), "start_time": "10:00", "end_time": "12:00",
        "duration_minutes": 30, "location": "미래관 205호", "note": "상담 전에 질문을 정리해 오세요.",
    })["slot_ids"]
    prof.close()
    return slots


@pytest.mark.parametrize(("width", "height"), [(360, 640), (390, 844), (768, 1024), (1366, 860)])
def test_first_time_booking_to_cancel(server, browser, journey_slots, width, height):  # noqa: F811
    base, _ = server
    s = Session(browser, base, f"student-{width}@example.test", {"width": width, "height": height})
    p = s.page
    first, later = journey_slots[:2]
    initial = p.locator(f'.slot.open[data-slot-id="{first}"]')
    expect(initial).to_be_visible()
    capture(s, "student-first")
    initial.click()
    dialog = p.get_by_role("dialog", name="상담 예약", exact=True)
    expect(dialog).to_contain_text("미래관 205호")
    capture(s, "student-form")
    submit = dialog.get_by_role("button", name="예약하기", exact=True)
    expect(submit).to_be_in_viewport(ratio=1)
    expect(dialog.locator(".privacy-hint")).to_be_in_viewport(ratio=1)
    assert dialog.evaluate("el => document.activeElement === el")
    dialog.locator("input[placeholder='학생 이름']").fill("가상학생 한결")
    dialog.locator("textarea").fill("졸업 작품 주제를 정하고 싶습니다.")
    submit.click()
    s.toast("예약이 완료되었습니다.")
    expect(p.locator(".booking-active")).to_contain_text("10:00")
    expect(p.locator(".booking-active")).to_contain_text("09:30")
    expect(p.locator(".booking-active")).to_be_in_viewport(ratio=1)
    capture(s, "student-confirmed")
    p.get_by_role("link", name="내 예약", exact=True).click()
    card = p.locator(".card.booked")
    expect(card).to_contain_text("졸업 작품 주제를")
    expect(card.locator(".booking-deadline")).to_contain_text("09:30")
    bid = card.get_attribute("data-booking-id")
    expect(p.locator(".toast-success")).to_have_count(0)
    capture(s, "student-mine")
    card.get_by_role("link", name="취소 없이 시간 변경").click()
    p.locator(f'.slot.open[data-slot-id="{later}"]').click()
    change = p.get_by_role("dialog", name="예약 변경", exact=True)
    expect(change).to_contain_text("10:00")
    expect(change).to_contain_text("10:30")
    change.get_by_role("button", name="이 시간으로 변경").click()
    s.toast("예약이 변경되었습니다.")
    expect(p.locator(".booking-active")).to_contain_text("10:30")
    p.get_by_role("link", name="내 예약", exact=True).click()
    expect(card).to_have_attribute("data-booking-id", bid)
    cancel = card.get_by_role("button", name="예약 취소", exact=True)
    cancel.click()
    capture(s, "student-cancel")
    dialog = p.get_by_role("dialog", name="예약 취소", exact=True)
    expect(dialog).to_contain_text("10:30–11:00")
    expect(dialog).to_contain_text("미래관 205호")
    keep = dialog.get_by_role("button", name="예약 유지", exact=True)
    expect(keep).to_be_focused()
    keep.click()
    expect(cancel).to_be_visible()
    assert request(s, "GET", "/api/bookings/mine")[0]["status"] == "booked"
    cancel.click()
    dialog.get_by_role("button", name="예약 취소", exact=True).click()
    expect(p.locator(".card.cancelled")).to_have_count(1)
    assert request(s, "GET", "/api/bookings/mine")[0]["status"] == "cancelled"
    s.close()
