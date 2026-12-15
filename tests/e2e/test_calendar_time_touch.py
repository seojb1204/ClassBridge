"""A blank time cell only pre-fills the existing role-specific flow, never saves."""
import os

import pytest
from playwright.sync_api import expect

from tests.conftest import future_day
from tests.e2e.quality_helpers import go_to_day, request
from tests.e2e.test_e2e import Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


@pytest.mark.parametrize("email", ["prof@test.ac.kr", "admin@test.ac.kr"])
def test_empty_time_prefills_both_registration_kinds(server, browser, email):  # noqa: F811
    base, _ = server
    session = Session(browser, base, email, {"width": 390, "height": 844}, service_workers="block")
    p = session.page
    p.route("**/api/slots?*", lambda r: r.fulfill(json=[]))
    p.route("**/api/lectures?*", lambda r: r.fulfill(json=[]))
    writes = []
    p.on("request", lambda r: writes.append(r.url) if r.method in ("POST", "PATCH", "PUT", "DELETE") else None)
    session.go("/slots")
    cell = p.locator(".calendar-time-cell").first
    cell.wait_for()
    expected_date = p.locator(".week-nav strong").get_attribute("aria-label").split(" – ")[0]
    # Pick 11:15 within the hourly hit area, not its keyboard default (11:00).
    box = cell.bounding_box()
    cell.click(position={"x": box["width"] / 2, "y": box["height"] * .375})
    expect(p.get_by_role("heading", name="일정 등록")).to_be_visible()
    expect(p.get_by_label("시작", exact=True)).to_have_value("11:15")
    expect(p.get_by_label("종료", exact=True)).to_have_value("11:45")
    picked_date = p.get_by_label("날짜(시작일)", exact=True).input_value()
    assert picked_date[5:7].lstrip("0") + "월" in expected_date
    p.get_by_role("button", name="강의", exact=True).click()
    expect(p.get_by_label("날짜", exact=True)).to_have_value(picked_date)
    expect(p.get_by_label("시작 (한국 시간)", exact=True)).to_have_value("11:15")
    expect(p.get_by_label("종료 (한국 시간)", exact=True)).to_have_value("11:45")
    assert not writes
    session.close()


def test_student_blank_time_does_not_create_booking(server, browser):  # noqa: F811
    base, _ = server
    session = Session(browser, base, "grid-student@test.ac.kr", {"width": 390, "height": 844}, service_workers="block")
    p = session.page
    p.route("**/api/slots?*", lambda r: r.fulfill(json=[]))
    session.go("/booking")
    writes = []
    p.on("request", lambda r: writes.append(r.url) if r.method in ("POST", "PATCH", "PUT", "DELETE") else None)
    p.get_by_role("button", name="달력형", exact=True).click()
    p.locator(".calendar-time-cell").first.focus()
    p.keyboard.press("Enter")
    message = "이 시간에는 예약 가능한 상담이 없습니다. 등록된 상담 시간을 선택해 주세요."
    expect(p.get_by_text(message, exact=True)).to_be_visible()
    assert p.url.endswith("#/booking")
    assert not writes
    assert p.locator(".lecture-create-form").count() == 0
    session.close()


@pytest.mark.parametrize("width", [360, 1366])
def test_keyboard_skips_covered_blank_buttons_and_preselects_free_quarter(server, browser, width):  # noqa: F811
    base, _ = server
    s = Session(browser, base, "prof@test.ac.kr", {"width": width, "height": 800}, service_workers="block")
    page = s.page
    day = future_day(3 if width == 360 else 18)
    ids = request(s, "POST", "/api/slots", {
        "start_date": str(day), "start_time": "11:00", "end_time": "12:30", "duration_minutes": 30,
    })["slot_ids"]
    go_to_day(s, day)
    grid = page.get_by_role("group", name="달력형 주간 시간표")
    expect(grid.locator("button.calendar-time-cell[tabindex='0']")).to_have_count(1)
    expect(grid.get_by_role("button", name="예약 0명 일정 보기").first).to_be_visible()
    expect(page.locator(".week-nav").get_by_role("heading", level=2)).to_be_visible()
    column = f"button.calendar-time-cell[aria-label^='{day.month}월 {day.day}일 ']"
    cells = grid.locator(column)
    assert all("11:00" not in value for value in cells.evaluate_all("els => els.map(el => el.ariaLabel)"))
    before = grid.locator(column + "[aria-label$='10:00 시간 선택']")
    after = grid.locator(column + "[aria-label$='12:30 시간 선택']")
    before.focus()
    page.keyboard.press("End")
    last = grid.locator("button.calendar-time-cell").last
    expect(last).to_be_focused()
    page.keyboard.press("ArrowRight")
    expect(last).to_be_focused()
    page.keyboard.press("Home")
    page.keyboard.press("ArrowLeft")
    expect(grid.locator("button.calendar-time-cell").first).to_be_focused()
    before.focus()
    page.keyboard.press("ArrowDown")
    expect(after).to_be_focused()
    page.keyboard.press("ArrowUp")
    expect(before).to_be_focused()
    page.keyboard.press("Tab")
    expect(grid.locator(f"button[data-slot-id='{ids[0]}']")).to_be_focused()
    page.keyboard.press("Shift+Tab")
    expect(before).to_be_focused()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(page.get_by_label("시작", exact=True)).to_have_value("12:30")
    expect(page.get_by_label("날짜(시작일)", exact=True)).to_have_value(str(day))
    s.close()
