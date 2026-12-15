"""Use the reviewed timetable entry to register a student without typing the time again."""
import os

import pytest
from playwright.sync_api import expect

from tests.conftest import future_day
from tests.e2e.quality_helpers import capture, go_to_day, request
from tests.e2e.test_e2e import MOBILE, PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def make_slot(staff, days, group=False):
    day = future_day(days)
    sid = request(staff, "POST", "/api/slots", {
        "start_date": str(day), "start_time": "11:15", "end_time": "11:45", "duration_minutes": 30,
        "kind": "group" if group else "individual", "capacity": 2 if group else 1,
        "location": "진로상담실", "note": "준비한 이력서를 가져오세요.",
    })["slot_ids"][0]
    row, = request(staff, "GET", f"/api/slots?start={day}&days=1")
    assert row["id"] == sid
    return day, row


def open_booking(staff, day, row, check_edit=False):
    go_to_day(staff, day)
    p = staff.page
    p.locator(f'.slot[data-slot-id="{row["id"]}"]').click()
    dialog = p.get_by_role("dialog")
    shortcut = dialog.get_by_role("button", name="이 시간에 예약 등록", exact=True)
    if check_edit:
        capture(staff, "existing-entry")
        expect(shortcut).to_be_in_viewport(ratio=1, timeout=2000)
        location = dialog.get_by_label("장소", exact=True)
        location.fill("아직 저장하지 않은 수정")
        expect(shortcut).to_be_disabled()
        expect(dialog.get_by_role("status")).to_contain_text("수정 내용을 저장")
        p.once("dialog", lambda d: d.dismiss())
        p.keyboard.press("Escape")
        expect(location).to_have_value("아직 저장하지 않은 수정")
        location.fill(row["location"])
        expect(shortcut).to_be_enabled()
    shortcut.click(timeout=3000)
    form = p.locator(".staff-booking-form")
    expect(form).to_contain_text("11:15–11:45")
    expect(form).to_contain_text("진로상담실")
    expect(form.locator('input[type="time"], input[type="date"]')).to_have_count(0)
    return form


@pytest.mark.parametrize("group", [False, True])
def test_staff_registers_in_reviewed_slot_without_retyping_times(server, browser, group):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, "admin@test.ac.kr" if group else "prof@test.ac.kr",
                    PC if group else {"width": 360, "height": 640}, service_workers="block")
    student = Session(browser, base, "present@test.ac.kr" if group else "other@test.ac.kr", MOBILE)
    day, row = make_slot(staff, 9 if group else 2, group)
    if group:
        request(staff, "POST", "/api/bookings", {"slot_id": row["id"], "applicant_name": "첫 번째 학생"})
    form = open_booking(staff, day, row, check_edit=not group)
    page = staff.page
    save = form.get_by_role("button", name="예약 등록", exact=True)
    expect(save).to_be_in_viewport(ratio=1)
    if group:
        expect(form).to_contain_text("남은 자리 1/2명")
        form.get_by_label("학생 계정 연결 (선택)", exact=True).fill("present@")
        form.locator(".student-option").click()
    else:
        save.click()
        assert form.locator("input:invalid").count() == 1
        form.get_by_label("학생 이름 *", exact=True).fill("가상학생 다온")
    capture(staff, "existing-register")
    with page.expect_response(base + "/api/bookings") as posted:
        save.click()
    req = posted.value.request.post_data_json
    assert req["slot_id"] == row["id"] and req["expected_slot_revision"] == row["revision"]
    assert not {"start_at", "end_at", "location"}.intersection(req)
    staff.toast("예약을 등록했습니다")
    event = page.locator(f'.slot.reserved[data-slot-id="{row["id"]}"]')
    expect(event).to_be_visible()
    event.click()
    expect(page.get_by_role("dialog")).to_contain_text(f"예약 {row['capacity']}명")
    expect(page.get_by_role("button", name="이 시간에 예약 등록")).to_have_count(0)
    updated, = request(staff, "GET", f"/api/slots?start={day}&days=1")
    assert updated["id"] == row["id"] and updated["remaining"] == 0
    mine = request(student, "GET", "/api/bookings/mine")
    if group:
        assert len(mine) == 1 and mine[0]["slot"]["id"] == row["id"]
        assert "첫 번째 학생" not in str(mine)
        student.go("/my-bookings")
        expect(student.page.locator(".booking.booked")).to_contain_text("진로상담실")
    else:
        assert not mine
        booking, = request(staff, "GET", f"/api/bookings?start={day}&days=1")
        assert booking["applicant_name"] == "가상학생 다온" and booking["student_id"] is None
    student.close()
    staff.close()


def test_registration_survives_room_change_and_stops_at_last_seat(server, browser):  # noqa: F811
    base, _ = server
    prof = Session(browser, base, "prof@test.ac.kr", MOBILE, service_workers="block")
    student = Session(browser, base, "last@example.test", MOBILE)
    day, row = make_slot(prof, 16)
    form = open_booking(prof, day, row)
    name = form.get_by_label("학생 이름 *", exact=True)
    name.fill("가상학생 봄")
    save = form.get_by_role("button", name="예약 등록", exact=True)
    path = f"/api/slots/{row['id']}"
    request(prof, "PATCH", path, {"location": "변경된 상담실"})
    save.click()
    expect(form.get_by_role("alert")).to_contain_text("변경")
    expect(save).not_to_be_visible()
    expect(name).to_have_value("가상학생 봄")
    assert request(prof, "GET", f"/api/bookings?start={day}&days=1") == []
    form.get_by_role("button", name="최신 일정 확인").click()
    expect(form).to_contain_text("변경된 상담실")
    expect(name).to_have_value("가상학생 봄")
    expect(save).to_be_visible()
    request(student, "POST", "/api/bookings", {"slot_id": row["id"]})
    save.click()
    expect(form.get_by_role("alert")).to_contain_text("마감")
    expect(save).not_to_be_visible()
    expect(name).to_have_value("가상학생 봄")
    capture(prof, "existing-seat-lost")
    form.get_by_role("link", name="시간표로 돌아가기").click()
    prof.page.locator(f'.slot.reserved[data-slot-id="{row["id"]}"]').wait_for()
    booking, = request(prof, "GET", f"/api/bookings?start={day}&days=1")
    assert booking["student_email"] == "last@example.test"
    prof.close()
    student.close()


def test_missing_reply_does_not_add_a_second_unlinked_group_member(server, browser):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, "prof@test.ac.kr", MOBILE, service_workers="block")
    day, row = make_slot(staff, 37, True)
    assert row["bookable"] is False  # student window has not opened
    form = open_booking(staff, day, row)
    name = form.get_by_label("학생 이름 *", exact=True)
    name.fill("가상학생 여울")
    page = staff.page
    writes = []

    def lost(route):
        writes.append(route.request.method)
        assert route.fetch().status == 201
        route.fulfill(status=204)

    page.route("**/api/bookings", lost)
    form.get_by_role("button", name="예약 등록", exact=True).click()
    expect(form.get_by_role("alert")).to_contain_text("결과를 확인할 수 없습니다")
    expect(form.get_by_role("button", name="예약 등록", exact=True)).not_to_be_visible()
    name.press("Enter")
    form.get_by_role("link", name="예약 목록 확인").click()
    expect(page.locator(".mobile-bookings")).to_contain_text("가상학생 여울")
    assert writes == ["POST"]
    booking, = request(staff, "GET", f"/api/bookings?start={day}&days=1")
    assert booking["applicant_name"] == "가상학생 여울"
    staff.close()
