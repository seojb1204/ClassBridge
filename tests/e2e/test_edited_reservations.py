"""Multiple isolated accounts using the same real server, no network mocking."""
import os

import pytest
from playwright.sync_api import expect

from tests.conftest import future_day
from tests.e2e.quality_helpers import capture, request
from tests.e2e.test_e2e import MOBILE, PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def test_student_does_not_cancel_the_new_time_on_an_old_screen(server, browser):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, "prof@test.ac.kr", PC)
    student = Session(browser, base, "change@example.test", MOBILE)
    slots = request(staff, "POST", "/api/slots", {
        "start_date": str(future_day()), "start_time": "09:00", "end_time": "10:00", "duration_minutes": 30,
    })["slot_ids"]
    b = request(student, "POST", "/api/bookings", {"slot_id": slots[0], "topic": "일정 변경 검증"})
    student.go("/my-bookings")
    student.page.get_by_role("button", name="예약 취소", exact=True).click()
    confirmation = student.page.get_by_role("dialog", name="예약 취소")
    expect(confirmation).to_contain_text("09:00")
    request(staff, "POST", f"/api/bookings/{b['id']}/reschedule", {"new_slot_id": slots[1]})
    confirmation.get_by_role("button", name="예약 취소", exact=True).click()
    student.toast("예약 시간이 바뀌어 취소하지 않았습니다")
    expect(student.page.locator(".card.booked")).to_contain_text("09:30")
    assert request(student, "GET", "/api/bookings/mine")[0]["status"] == "booked"
    capture(student, "stale-cancel")
    student.close()
    staff.close()


def test_two_staff_compare_notes_without_losing_their_draft(server, browser):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, "prof@test.ac.kr", PC)
    admin = Session(browser, base, "admin@test.ac.kr", {"width": 768, "height": 1024})
    b = request(staff, "POST", "/api/bookings", {
        "start_at": f"{future_day()}T14:00:00+09:00", "end_at": f"{future_day()}T14:30:00+09:00",
        "applicant_name": "가상학생 한결", "topic": "졸업 작품 주제 선택",
    })
    for session in (staff, admin):
        session.go("/bookings")
        row = session.page.locator(f'tr[data-booking-id="{b["id"]}"]')
        row.get_by_role("button", name="예약·상담 상세").click()
        expect(session.page.get_by_role("dialog")).to_contain_text("가상학생 한결")
    draft = admin.page.get_by_label("교수자 상담 기록", exact=True)
    draft.fill("다음 상담에서 초안 검토")
    staff.page.get_by_label("교수자 상담 기록", exact=True).fill("작품 후보 두 가지를 비교하기로 함")
    staff.page.get_by_role("button", name="기록 저장").click()
    staff.toast("상담 기록을 저장했습니다.")
    admin.page.get_by_role("button", name="기록 저장").click()
    comparison = admin.page.locator(".note-comparison")
    expect(comparison).to_contain_text("작품 후보 두 가지를 비교하기로 함")
    expect(draft).to_have_value("다음 상담에서 초안 검토")
    assert request(staff, "GET", f"/api/bookings/{b['id']}/note")["note"] == "작품 후보 두 가지를 비교하기로 함"
    capture(admin, "compare-notes")
    comparison.get_by_role("button", name="확인 후 계속 작성").click()
    merged = "작품 후보 두 가지를 비교하기로 함. 다음 상담에서 초안 검토"
    draft.fill(merged)
    admin.page.get_by_role("button", name="기록 저장").click()
    admin.toast("상담 기록을 저장했습니다.")
    assert request(staff, "GET", f"/api/bookings/{b['id']}/note")["note"] == merged
    admin.go("/staff/insights")
    admin.page.get_by_role("searchbox", name="상담 기록 검색").fill("한결")
    with admin.page.expect_response("**/api/staff/notes/search") as result:
        admin.page.get_by_role("button", name="검색", exact=True).click()
    assert result.value.request.method == "POST" and "?" not in result.value.url
    assert result.value.request.post_data_json["q"] == "한결"
    expect(admin.page.locator(".consult-note-card")).to_contain_text(merged)
    admin.close()
    staff.close()
