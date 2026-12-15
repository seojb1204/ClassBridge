"""Faculty changes a real appointment while another student takes the proposed seat."""
import os

import pytest
from playwright.sync_api import expect

from tests.conftest import future_day
from tests.e2e.quality_helpers import capture, go_to_day, request
from tests.e2e.test_e2e import MOBILE, PC, Session, browser, local_web_server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")
SMALL = {"width": 360, "height": 640}


@pytest.fixture
def server(tmp_path_factory):
    yield from local_web_server(tmp_path_factory)


def create(staff, day, location):
    return request(staff, "POST", "/api/slots", {
        "start_date": str(day), "start_time": "14:15", "end_time": "14:45", "duration_minutes": 30,
        "location": location,
    })["slot_ids"][0]


def test_move_after_lost_seat_preserves_one_record_and_shows_reason_to_student(server, browser):  # noqa: F811
    base, _ = server
    prof = Session(browser, base, "prof@test.ac.kr", SMALL, service_workers="block")
    student = Session(browser, base, "move-student@test.ac.kr", MOBILE)
    other = Session(browser, base, "other-student@test.ac.kr", PC)
    day, nearer, far = future_day(3), future_day(10), future_day(52)
    s1, s2, s3 = [create(prof, d, room) for d, room in [
        (day, "연구실"), (nearer, "진로상담실"), (far, "회의실")]]
    b = request(student, "POST", "/api/bookings", {
        "slot_id": s1, "applicant_name": "가상학생 봄", "topic": "진로 설계",
    })
    path = f"/api/bookings/{b['id']}"
    request(prof, "PUT", path + "/note", {"note": "다음 시간에 진로 방향 검토"})
    prof.go("/bookings")
    p = prof.page
    card = p.locator(".mobile-bookings details").filter(has_text="가상학생 봄")
    card.locator("summary").click()
    card.get_by_role("button", name="예약·상담 상세").click()
    p.get_by_role("button", name="일정 조정", exact=True).click()
    dialog = p.get_by_role("dialog", name="기존 예약 시간 변경")
    expect(dialog).to_be_visible()
    expect(dialog).to_contain_text("학생에게 표시")
    expect(dialog).to_contain_text("가상학생 봄")
    days = dialog.get_by_role("group", name="빈 시간이 있는 날짜")
    expect(days.get_by_role("button")).to_have_count(2)
    select = dialog.get_by_role("combobox", name="변경 후 시간", exact=True)
    expect(select).to_be_disabled()
    expect(dialog).to_contain_text("이 날짜에 빈 시간이 없습니다")
    capture(prof, "staff-move")
    days.get_by_role("button").first.click()
    expect(select).to_be_enabled()
    expect(select).to_have_value("")
    select.select_option(str(s2))
    expect(dialog).to_contain_text("진로상담실")
    reason = dialog.get_by_label("사유 (선택)", exact=True)
    reason.fill("학과 행사 일정 조정")
    confirm = dialog.get_by_role("button", name="시간 변경", exact=True)
    request(other, "POST", "/api/bookings", {"slot_id": s2})
    confirm.click()
    expect(dialog.get_by_role("alert")).to_contain_text("기존 예약은 유지")
    expect(reason).to_have_value("학과 행사 일정 조정")
    expect(days.get_by_role("button")).to_have_count(1)
    expect(select).to_be_disabled()
    assert request(student, "GET", "/api/bookings/mine")[0]["slot"]["id"] == s1
    capture(prof, "staff-move-conflict")
    days.get_by_role("button").click()
    expect(dialog.get_by_label("변경 후 날짜", exact=True)).to_have_value(str(far))
    select.select_option(str(s3))
    expect(dialog).to_contain_text("회의실")
    expect(reason).to_have_value("학과 행사 일정 조정")
    expect(confirm).to_be_in_viewport(ratio=1)
    capture(prof, "staff-move-confirm")
    with p.expect_response(base + path + "/reschedule") as result:
        confirm.click()
    assert result.value.status == 200
    sent = result.value.request.post_data_json
    assert sent["expected_slot_id"] == s1 and sent["new_slot_id"] == s3 and sent["expected_new_slot_revision"]
    prof.toast("기존 예약의 시간을 변경했습니다")
    mine, = request(student, "GET", "/api/bookings/mine")
    assert mine["id"] == b["id"] and mine["slot"]["id"] == s3 and mine["unread_update"]
    assert request(prof, "GET", path + "/note")["note"] == "다음 시간에 진로 방향 검토"
    assert request(other, "GET", "/api/bookings/mine")[0]["slot"]["id"] == s2
    student.go("/my-bookings")
    page = student.page
    page.get_by_role("button", name="변경 내용 확인").click()
    updates = page.get_by_role("dialog", name="예약 변경 내용")
    expect(updates).to_contain_text("학과 행사 일정 조정")
    expect(updates).to_contain_text("회의실")
    expect(updates).not_to_contain_text("다음 시간에 진로 방향")
    assert updates.locator(".update-when span:last-child").all_text_contents() == ["14:15–14:45"] * 2
    if far.year != day.year:
        expect(updates).to_contain_text(f"{far.year}년")
    capture(student, "student-move-notice")
    updates.get_by_role("button", name="확인했어요").click()
    expect(updates).to_have_count(0)
    assert not request(student, "GET", "/api/bookings/mine")[0]["unread_update"]
    for s in (student, prof, other):
        s.close()


def test_a_new_move_arriving_before_or_during_review_stays_consistent(server, browser):  # noqa: F811
    base, _ = server
    admin = Session(browser, base, "admin@test.ac.kr", PC)
    student = Session(browser, base, "updates-calendar@example.test", MOBILE, service_workers="block")
    ids = [create(admin, future_day(delta), room) for delta, room in [
        (8, "기존 실습실"), (15, "중간 장소"), (22, "최신 장소"), (29, "새 장소")]]
    b = request(student, "POST", "/api/bookings", {"slot_id": ids[0]})
    path = f"/api/bookings/{b['id']}"

    def move(index):
        request(admin, "POST", path + "/reschedule", {
            "new_slot_id": ids[index], "expected_slot_id": ids[index - 1], "reason": f"시간 변경 {index}",
        })

    move(1)
    page = student.page
    page.reload()
    review = page.get_by_role("button", name="예약 알림 확인", exact=True)
    expect(review).to_be_in_viewport(ratio=1)
    capture(student, "student-change-alert")
    review.click()
    expect(page.get_by_role("dialog")).to_contain_text("시간 변경 1")
    page.get_by_role("button", name="나중에 확인").click()
    expect(review).to_be_visible()
    student.go("/my-bookings")
    expect(page.locator(".booking.booked")).to_contain_text("중간 장소")
    move(2)
    page.get_by_role("button", name="변경 내용 확인").click()
    dialog = page.get_by_role("dialog", name="예약 변경 내용")
    expect(dialog).to_contain_text("시간 변경 2")
    expect(dialog).to_contain_text("최신 장소")
    assert "slot " not in dialog.inner_text()
    move(3)
    dialog.get_by_role("button", name="확인했어요").click()
    expect(page.locator(".booking.booked")).to_contain_text("새 장소")
    expect(page.locator(".booking.booked")).to_contain_text("변경됨 · 미확인")
    assert request(student, "GET", "/api/bookings/mine")[0]["unread_update"]
    page.get_by_role("button", name="변경 내용 확인").click()
    expect(dialog).to_contain_text("시간 변경 3")
    dialog.get_by_role("button", name="확인했어요").click()
    expect(dialog).to_have_count(0)
    assert not request(student, "GET", "/api/bookings/mine")[0]["unread_update"]
    student.close()
    admin.close()


def test_group_cancellation_and_alerts_on_first_screen(server, browser):  # noqa: F811
    base, _ = server
    prof = Session(browser, base, "prof@test.ac.kr", SMALL)
    first = Session(browser, base, "first@test.ac.kr", SMALL)
    second = Session(browser, base, "second@test.ac.kr", PC)
    day = future_day(8)
    slot, = request(prof, "POST", "/api/slots", {
        "start_date": str(day), "start_time": "13:00", "end_time": "13:30",
        "kind": "group", "capacity": 2, "duration_minutes": 30, "location": "세미나실",
    })["slot_ids"]
    for member in (first, second):
        request(member, "POST", "/api/bookings", {"slot_id": slot})
    p = prof.page
    go_to_day(prof, day)

    def open_cancellation():
        p.locator(f'.slot[data-slot-id="{slot}"]').click()
        p.get_by_role("button", name="시간·장소 설정").click()
        p.get_by_role("button", name="이 시간 취소").click()

    open_cancellation()
    dialog = p.get_by_role("dialog", name="상담 시간 취소")
    expect(dialog).to_contain_text("학생 2명의 예약이 모두 취소")
    expect(dialog).to_contain_text("세미나실")
    dialog.get_by_role("button", name="상담 시간 유지").click()
    for member in (first, second):
        assert request(member, "GET", "/api/bookings/mine")[0]["status"] == "booked"
    open_cancellation()
    dialog.get_by_label("취소 사유").fill("세미나실 점검으로 다음 주 다시 신청해 주세요.")
    confirm = dialog.get_by_role("button", name="상담 시간 취소")
    expect(confirm).to_be_in_viewport(ratio=1)
    capture(prof, "cancel-group")
    confirm.click()
    prof.toast("예약 2건 취소")
    for member in (first, second):
        page = member.page
        page.reload()
        alert = page.locator(".booking-alert")
        expect(alert).to_contain_text("취소된 예약")
        expect(alert).to_be_in_viewport(ratio=1)
        capture(member, "student-cancel-alert")
        alert.get_by_role("button", name="예약 알림 확인").click()
        expect(page.get_by_role("dialog")).to_contain_text("세미나실 점검")
        page.get_by_role("button", name="확인했어요").click()
        expect(alert).to_have_count(0)
        row, = request(member, "GET", "/api/bookings/mine")
        assert row["status"] == "cancelled" and not row["unread_update"]
        member.close()
    prof.close()


def test_manual_day_selection_ignores_a_late_response_and_never_moves_implicitly(server, browser):  # noqa: F811
    base, _ = server
    admin = Session(browser, base, "admin@test.ac.kr", PC, service_workers="block")
    page = admin.page
    days = [future_day(n) for n in (4, 11, 18, 25, 32)]
    ids = [create(admin, d, f"상담실 {i + 1}") for i, d in enumerate(days)]
    b = request(admin, "POST", "/api/bookings", {"slot_id": ids[0], "applicant_name": "가상학생 여름"})
    admin.go("/bookings")
    page.locator(f'tr[data-booking-id="{b["id"]}"]').get_by_role("button", name="예약·상담 상세").click()
    page.get_by_role("button", name="일정 조정").click()
    dialog = page.get_by_role("dialog", name="기존 예약 시간 변경")
    expect(dialog).to_contain_text("변경 이력에 남습니다")
    expect(dialog).not_to_contain_text("학생에게 표시")
    dialog.get_by_role("button", name="전체 4일").click()
    expect(dialog.locator(".move-day-buttons button")).to_have_count(4)
    delayed = []
    path = f"**/api/slots?start={days[1]}&days=1"
    page.route(path, lambda route: delayed.append((route, route.fetch())), times=1)
    control = dialog.get_by_label("변경 후 날짜", exact=True)
    times = dialog.get_by_role("combobox", name="변경 후 시간")
    with page.expect_request(path):
        control.fill(str(days[1]))
    expect(times).to_be_disabled()
    control.fill(str(days[2]))
    expect(times).to_contain_text("상담실 3")
    with page.expect_response(path):
        delayed[0][0].fulfill(response=delayed[0][1])
    dialog.get_by_role("button", name="시간 변경").click()
    expect(dialog.get_by_role("alert")).to_contain_text("선택")
    expect(times).not_to_contain_text("상담실 2")
    expect(times).to_have_value("")
    times.select_option(str(ids[2]))
    expect(dialog.locator(".move-selection")).to_contain_text("상담실 3")
    capture(admin, "staff-move-manual")
    dialog.get_by_role("button", name="닫기", exact=True).click()
    booking, = request(admin, "GET", "/api/bookings")
    assert booking["slot"]["id"] == ids[0]
    admin.close()
