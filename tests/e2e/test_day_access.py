"""Dense intervals and hidden lectures, using actual server data."""
import os

import pytest
from playwright.sync_api import expect

from tests.conftest import future_day
from tests.e2e.quality_helpers import capture, go_to_day, request
from tests.e2e.test_e2e import PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


@pytest.mark.parametrize("width,height", [(360, 640), (768, 1024), (1366, 860)])
def test_dense_consultations_and_covered_lectures(server, browser, width, height):  # noqa: F811
    base, _ = server
    prof = Session(browser, base, "prof@test.ac.kr", {"width": width, "height": height}, service_workers="block")
    p = prof.page
    day = future_day(1)
    start = {360: 9, 768: 11, 1366: 13}[width]
    start_at, end_at = f"{start:02}:00", f"{start + 1:02}:00"
    lecture = request(prof, "POST", "/api/lectures", {"title": "현장 실습 세미나", "date": str(day),
                      "start_time": start_at, "end_time": end_at, "weeks": 3, "location": "세미나실"})[0]
    slots = request(prof, "POST", "/api/slots", {
        "start_date": str(day), "start_time": start_at, "end_time": end_at, "duration_minutes": 5,
    })["slot_ids"]
    request(prof, "POST", "/api/bookings", {
        "slot_id": slots[5], "applicant_name": "가상학생 윤슬", "topic": "현장 실습 상담",
    })
    go_to_day(prof, day)
    group = p.locator(f'.week-grid .compact-group[data-slot-ids~="{slots[5]}"]')
    expect(group).to_be_visible()
    expect(group).to_contain_text("5분 × 12")
    expect(group).to_contain_text("예약 1명")
    assert group.bounding_box()["height"] >= 65
    expect(p.locator(f'.week-grid .lecture[data-slot-id="{lecture["id"]}"]')).to_have_count(0)
    capture(prof, "dense-week")
    group.click()
    dialog = p.get_by_role("dialog")
    rows = dialog.locator(".day-option")
    expect(rows).to_have_count(12)
    assert rows.evaluate_all("rows => rows.every(r => r.offsetHeight >= 44 && r.scrollWidth <= r.clientWidth + 1)")
    expect(rows.nth(5)).to_contain_text("가상학생 윤슬")
    capture(prof, "dense-times")
    rows.nth(5).click()
    dialog.get_by_role("button", name="예약 상세", exact=True).click()
    expect(dialog).to_contain_text("가상학생 윤슬")
    p.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    header = p.locator(f'button.day-head[data-day="{day}"]')
    header.focus()
    p.keyboard.press("Enter")
    course = dialog.locator(f'[data-event-type="lecture"][data-slot-id="{lecture["id"]}"]')
    expect(course).to_contain_text("세미나실")
    if width == 360:
        capture(prof, "overlap-day")
    course.click()
    expect(dialog.get_by_label("강의명", exact=True)).to_have_value("현장 실습 세미나")
    p.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    if width == 1366:
        student = Session(browser, base, "fast@example.test", PC, service_workers="block")
        panel = student.page
        group = panel.locator(f'.week-grid .compact-group[data-slot-ids~="{slots[5]}"]')
        expect(group).to_contain_text("11건 가능")
        group.click()
        choices = panel.get_by_role("dialog")
        expect(choices.locator(f'[data-slot-id="{slots[5]}"]')).to_be_disabled()
        expect(choices).not_to_contain_text("윤슬")
        panel.go_back()
        expect(choices).to_have_count(0)
        expect(group).to_be_focused()
        group.click()
        choices.locator(f'[data-slot-id="{slots[6]}"]').click()
        expect(choices).to_contain_text(f"{start}:30")
        choices.get_by_role("button", name="예약하기", exact=True).click()
        student.toast("예약이 완료되었습니다.")
        assert request(student, "GET", "/api/bookings/mine")[0]["slot"]["id"] == slots[6]
        expect(group).to_contain_text("내 예약")
        student.close()
    prof.close()


def test_only_empty_cancelled_slots_can_be_removed_after_explicit_review(server, browser):  # noqa: F811
    base, _ = server
    prof = Session(browser, base, "prof@test.ac.kr", {"width": 360, "height": 640})
    p = prof.page
    day = future_day(9)
    empty, used = request(prof, "POST", "/api/slots", {
        "start_date": str(day), "start_time": "14:00", "end_time": "15:00", "duration_minutes": 30,
    })["slot_ids"]
    request(prof, "POST", "/api/bookings", {"slot_id": used, "applicant_name": "가상학생 은하"})
    for slot in [empty, used]:
        request(prof, "POST", f"/api/slots/{slot}/cancel", {"force": True, "reason": "가상 취소 확인"})
    go_to_day(prof, day)
    p.locator(f'button.day-head[data-day="{day}"]').click()
    dialog = p.get_by_role("dialog")
    dialog.locator("summary").click()
    expect(dialog.locator(".day-option")).to_have_count(1)
    dialog.locator(f'[data-slot-id="{empty}"]').click()
    expect(dialog).to_contain_text("복원할 수 없습니다")
    dialog.get_by_role("button", name="삭제", exact=True).click()
    prof.toast("빈 상담 시간을 삭제했습니다")
    result = request(prof, "GET", f"/api/slots?start={day}&days=1")
    assert [s["id"] for s in result] == [used]
    prof.close()
