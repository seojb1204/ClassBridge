"""Find one student in a group, handle an outcome and stay on the current list."""
import os
import sqlite3
from datetime import datetime, time, timedelta

import pytest
from playwright.sync_api import expect

from app.db import utcnow
from app.timeutil import KST, today_kst
from tests.conftest import future_day
from tests.e2e.quality_helpers import capture, request
from tests.e2e.test_e2e import MOBILE, PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def test_find_group_member_fix_outcome_and_keep_today_page(server, browser):  # noqa: F811
    base, db = server
    prof = Session(browser, base, "prof@test.ac.kr", {"width": 360, "height": 640})
    people = [Session(browser, base, f"spring{i}@example.test", MOBILE) for i in range(2)]
    slot = request(prof, "POST", "/api/slots", {
        "start_date": str(future_day()), "start_time": "09:00", "end_time": "09:30", "duration_minutes": 30,
        "kind": "group", "capacity": 3,
    })["slot_ids"][0]
    for i, student in enumerate(people):
        request(student, "POST", "/api/bookings", {
            "slot_id": slot, "applicant_name": ["한가을", "이겨울"][i], "student_number": f"2026100{i}",
            "topic": ["인턴십 준비", "대학원 진학"][i],
        })
    now = utcnow()
    lower = datetime.combine(today_kst(now), time.min, tzinfo=KST).astimezone(now.tzinfo)
    start = max(now - timedelta(minutes=10), lower)
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE slots SET start_at=?, end_at=? WHERE id=?",
                     (start.replace(tzinfo=None).isoformat(" ", timespec="microseconds"),
                      (now + timedelta(minutes=20)).replace(tzinfo=None).isoformat(" ", timespec="microseconds"), slot))
    prof.go("/bookings")
    p = prof.page
    p.get_by_role("link", name="오늘 예약 2건").click()
    expect(p.get_by_role("heading", name="오늘 상담 일정")).to_be_visible()
    search = p.get_by_role("searchbox", name="예약 학생 검색")
    with p.expect_response("**/api/bookings/search") as query:
        search.fill("20261001")
    assert query.value.request.post_data_json["q"] == "20261001" and "?" not in query.value.url
    cards = p.locator(".mobile-bookings details")
    expect(cards).to_have_count(1)
    expect(cards).to_contain_text("이겨울")
    cards.locator("summary").click()
    capture(prof, "group-roster")
    cards.get_by_role("button", name="예약·상담 상세").click()
    dialog = p.get_by_role("dialog")
    expect(dialog).to_contain_text("대학원 진학")
    dialog.get_by_label("교수자 상담 기록", exact=True).fill("지원 전공 비교")
    dialog.get_by_role("button", name="기록 저장").click()
    prof.toast("상담 기록을 저장했습니다")
    # The success notice must not consume the next tap in the action area.
    toast = p.locator(".toast-success").bounding_box()
    actions = dialog.locator(".modal-actions").bounding_box()
    heading = dialog.get_by_role("heading").bounding_box()
    assert toast["y"] + toast["height"] <= heading["y"] < actions["y"]
    capture(prof, "group-saved")
    dialog.get_by_role("button", name="미참석", exact=True).click()
    expect(dialog).to_contain_text("이겨울 · 미참석")
    dialog.get_by_role("button", name="상담 완료", exact=True).click()
    expect(dialog).to_contain_text("이겨울 · 완료")
    dialog.get_by_role("button", name="닫기", exact=True).click()
    expect(p.locator(".roster-count")).to_have_text("오늘 · 현재 예약 0건 (한국시간)")
    expect(search).to_have_value("20261001")
    p.get_by_role("button", name="조건 초기화").click()
    expect(cards).to_have_count(1)
    expect(cards).to_contain_text("한가을")
    assert p.url.endswith("#/bookings/today")
    for i, student in enumerate(people):
        mine = request(student, "GET", "/api/bookings/mine")
        assert mine[0]["status"] == ["booked", "completed"][i]
        assert "지원 전공 비교" not in str(mine)
        student.close()
    prof.close()


def test_roster_recovers_after_late_search_and_refreshes_with_a_dialog_guard(server, browser):  # noqa: F811
    base, _ = server
    prof = Session(browser, base, "prof@test.ac.kr", PC, service_workers="block")
    p = prof.page
    for i, name in enumerate(["가상학생 봄", "가상학생 여름"]):
        request(prof, "POST", "/api/bookings", {
            "start_at": f"{future_day(6)}T1{i}:00:00+09:00", "end_at": f"{future_day(6)}T1{i}:30:00+09:00",
            "applicant_name": name, "topic": ["복수전공 신청", "교환학생 준비"][i],
        })
    prof.go("/bookings")
    pending = []
    p.route("**/api/bookings/search", lambda route: pending.append(route), times=1)
    search = p.get_by_role("searchbox", name="예약 학생 검색")
    with p.expect_request("**/api/bookings/search"):
        search.fill("봄")
    with p.expect_response("**/api/bookings/search"):
        search.fill("여름")
    rows = p.locator(".roster-results tbody tr")
    expect(rows).to_have_count(1)
    expect(rows).to_contain_text("가상학생 여름")
    with p.expect_response("**/api/bookings/search"):
        pending[0].fulfill(json=[])
    expect(rows).to_have_count(1)
    capture(prof, "staff-search")
    rows.get_by_role("button", name="예약·상담 상세").click()
    note = p.get_by_label("교수자 상담 기록", exact=True)
    note.fill("기록 작성 중")
    request(prof, "POST", "/api/bookings", {
        "start_at": f"{future_day(6)}T12:00:00+09:00", "end_at": f"{future_day(6)}T12:30:00+09:00",
        "applicant_name": "또 다른 여름", "topic": "인턴십 준비",
    })
    p.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(note).to_have_value("기록 작성 중")
    expect(rows).to_have_count(1)
    note.fill("")
    p.get_by_role("dialog").get_by_role("button", name="닫기", exact=True).click()
    p.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(rows).to_have_count(2)
    expect(search).to_have_value("여름")
    prof.close()


def test_large_group_has_pages_and_retains_the_filter_after_cancellation(server, browser):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, "prof@test.ac.kr", {"width": 768, "height": 1024})
    slot = request(staff, "POST", "/api/slots", {
        "start_date": str(future_day(8)), "start_time": "14:00", "end_time": "15:00", "duration_minutes": 60,
        "kind": "group", "capacity": 51,
    })["slot_ids"][0]
    for i in range(51):
        request(staff, "POST", "/api/bookings", {"slot_id": slot, "applicant_name": f"행사 참가자 {i+1:02}"})
    staff.go("/bookings")
    p = staff.page
    search = p.get_by_role("searchbox", name="예약 학생 검색")
    search.fill("행사 참가자")
    expect(p.locator(".roster-count")).to_contain_text("51건 · 1–50번째")
    rows = p.locator(".roster-results tbody tr")
    expect(rows).to_have_count(50)
    p.get_by_role("button", name="다음", exact=True).click()
    expect(rows).to_have_count(1)
    expect(rows).to_contain_text("행사 참가자 51")
    rows.get_by_role("button", name="예약·상담 상세").click()
    dialog = p.get_by_role("dialog")
    dialog.get_by_role("button", name="예약 취소").click()
    expect(dialog).to_contain_text("행사 참가자 51")
    expect(dialog).to_contain_text("선택한 학생의 예약만")
    dialog.get_by_role("button", name="예약 취소", exact=True).click()
    expect(dialog.get_by_role("alert")).to_contain_text("사유를 입력")
    dialog.get_by_label("취소 사유", exact=False).fill("참석자 요청")
    expect(dialog.get_by_role("alert")).to_have_count(0)
    dialog.get_by_role("button", name="예약 취소", exact=True).click()
    expect(dialog).to_contain_text("행사 참가자 51 · 취소됨")
    dialog.get_by_role("button", name="닫기", exact=True).click()
    expect(rows).to_have_count(50)
    expect(search).to_have_value("행사 참가자")
    expect(p.locator(".roster-count")).to_contain_text("현재 예약 50건")
    p.get_by_label("예약 상태", exact=True).select_option("cancelled")
    expect(rows).to_have_count(1)
    expect(rows).to_contain_text("행사 참가자 51")
    staff.close()
