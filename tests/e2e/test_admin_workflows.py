"""Admin decisions are confirmed in the browser against a disposable local DB."""
import os
import sqlite3

import pytest
from playwright.sync_api import expect

from app.db import utcnow
from tests.conftest import future_day
from tests.e2e.quality_helpers import capture, request
from tests.e2e.test_e2e import MOBILE, PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def test_admin_protects_records_and_checks_latest_account_status(server, browser):  # noqa: F811
    base, _ = server
    student = Session(browser, base, "spring@example.test", MOBILE)
    admin = Session(browser, base, "admin@test.ac.kr", MOBILE)
    page = admin.page
    slot = request(admin, "POST", "/api/slots", {
        "start_date": str(future_day()), "start_time": "11:00", "end_time": "11:30", "duration_minutes": 30,
    })["slot_ids"][0]
    request(student, "POST", "/api/bookings", {"slot_id": slot, "applicant_name": "새봄"})
    admin.go("/admin/users")
    search = page.get_by_role("searchbox", name="이름·이메일 검색")
    search.fill("찾을 수 없는 이름")
    expect(page.get_by_text("조건에 맞는 계정이 없습니다.", exact=False)).to_be_visible()
    page.get_by_role("button", name="초기화", exact=True).click()
    expect(page.locator(".user-table")).to_be_visible()
    with page.expect_response("**/api/admin/users/search") as result:
        search.fill("spring@")
    assert result.value.request.post_data_json["q"] == "spring@"
    row = page.locator("tr[data-user-email='spring@example.test']")
    expect(row.locator(".badge")).to_have_text("활성")
    capture(admin, "account-active")
    dialog = page.get_by_role("dialog")
    row.get_by_role("button", name="계정 삭제").click()
    expect(dialog).to_contain_text("예약 1건")
    expect(dialog.get_by_role("button")).to_have_count(1)
    dialog.get_by_role("button", name="확인").click()
    row.get_by_role("button", name="비활성화").click()
    dialog.get_by_role("button", name="취소").click()
    expect(row.locator(".badge")).to_have_text("활성")
    row.get_by_role("button", name="비활성화").click()
    dialog.get_by_role("button", name="확인").click()
    expect(row.locator(".badge")).to_have_text("비활성")
    expect(search).to_have_value("spring@")
    assert student.ctx.request.get(base + "/api/me").status == 401
    row.get_by_role("button", name="활성화", exact=True).click()
    dialog.get_by_role("button", name="확인").click()
    expect(row.locator(".badge")).to_have_text("활성")
    assert student.ctx.request.get(base + "/api/me").status == 401
    student.close()
    student = Session(browser, base, "spring@example.test", MOBILE)
    student.go("/my-bookings")
    expect(student.page.locator(".card.booked")).to_have_count(1)
    admin.go("/admin/audit")
    page.get_by_label("작업 유형", exact=True).select_option("user.deactivate")
    expect(page.locator(".audit-table tbody tr")).to_have_count(1)
    expect(page.locator(".audit-table")).to_contain_text("spring@example.test")
    admin.close()
    student.close()


def test_settings_invalid_empty_conflict_and_history(server, browser):  # noqa: F811
    base, _ = server
    first = Session(browser, base, "admin@test.ac.kr", PC)
    second = Session(browser, base, "admin@test.ac.kr", {"width": 768, "height": 1024})
    for session in (first, second):
        session.go("/admin/settings")
    path = "/api/admin/settings"
    key = "booking_deadline_minutes"
    setting = second.page.locator(f'input[name="{key}"]')
    setting.fill("")
    second.page.get_by_role("button", name="저장", exact=True).click()
    expect(setting).to_be_focused()
    assert request(first, "GET", path)["values"][key] == 30
    setting.fill("90")
    first.page.locator(f'input[name="{key}"]').fill("60")
    first.page.get_by_role("button", name="저장", exact=True).click()
    first.toast("저장했습니다")
    second.page.get_by_role("button", name="저장", exact=True).click()
    dialog = second.page.get_by_role("dialog")
    expect(dialog).to_contain_text("현재 60 · 내 입력 90")
    capture(second, "setting-conflict")
    dialog.get_by_role("button", name="입력 유지하고 검토").click()
    expect(setting).to_have_value("90")
    assert request(first, "GET", path)["values"][key] == 60
    second.page.get_by_role("button", name="저장", exact=True).click()
    second.toast("저장했습니다")
    assert request(first, "GET", path)["values"][key] == 90
    first.go("/admin/audit")
    first.page.get_by_label("작업 유형", exact=True).select_option("settings.update")
    expect(first.page.locator(".audit-table tbody tr")).to_have_count(2)
    expect(first.page.locator(".audit-table tbody tr").first).to_contain_text("마감(분) 60 → 90")
    expect(first.page.locator(".toast")).to_have_count(0)
    capture(first, "setting-history")
    request(first, "PUT", path, {key: 30})
    first.close()
    second.close()


def test_audit_loads_older_rows_without_fetching_a_student_directory(server, browser):  # noqa: F811
    base, db = server
    admin = Session(browser, base, "admin@test.ac.kr", PC)
    at = utcnow().replace(tzinfo=None).isoformat(" ", timespec="microseconds")
    with sqlite3.connect(db) as conn:
        conn.executemany("INSERT INTO audit_logs (action,target_type,target_id,detail,at) "
                         "VALUES ('lecture.update','lecture',?,'{}',?)",
                         [(str(i), at) for i in range(51)])
    requested = []
    admin.page.on("request", lambda req: requested.append(req.url))
    admin.go("/admin/audit")
    admin.page.get_by_label("작업 유형", exact=True).select_option("lecture.update")
    logs = admin.page.locator(".audit-table tbody tr")
    expect(logs).to_have_count(50)
    expect(logs.first).to_contain_text("강의 #50")
    admin.page.get_by_role("button", name="이전 기록 더 보기").click()
    expect(logs).to_have_count(51)
    expect(logs.last).to_contain_text("강의 #0")
    assert not any("/api/admin/users" in url for url in requested)
    admin.close()


def test_account_pages_and_long_names_fit_a_small_screen(server, browser):  # noqa: F811
    base, db = server
    at = utcnow().replace(tzinfo=None).isoformat(" ", timespec="microseconds")
    with sqlite3.connect(db) as conn:
        conn.executemany("INSERT INTO users (google_sub,name,email,role,is_active,created_at) "
                         "VALUES (?,?,?,'student',1,?)",
                         [(f"fixture-{i}", "가상학생" + str(i).zfill(2) + "가" * 90,
                           f"roster-{i:02}" + "a" * 50 + "@example.test", at) for i in range(51)])
    admin = Session(browser, base, "admin@test.ac.kr", {"width": 360, "height": 640})
    admin.go("/admin/users")
    page = admin.page
    page.get_by_role("searchbox", name="이름·이메일 검색").fill("roster-")
    expect(page.get_by_text("1–50명 / 총 51명")).to_be_visible()
    page.get_by_role("button", name="다음", exact=True).click()
    expect(page.locator(".user-table tbody tr")).to_have_count(1)
    expect(page.locator(".user-table")).to_contain_text("가상학생50")
    assert page.locator(".table-wrap").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    page.get_by_role("button", name="이전", exact=True).click()
    expect(page.locator(".user-table tbody tr")).to_have_count(50)
    admin.close()
