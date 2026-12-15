"""Faculty registration and data exports must use the selected account."""
import csv
import os
from datetime import date

import pytest
from playwright.sync_api import expect

from tests.conftest import future_day
from tests.e2e.quality_helpers import capture, request
from tests.e2e.test_e2e import MOBILE, PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def track_directory(page):
    urls = []
    page.on("request", lambda r: urls.append((r.method, r.url)) if "/api/students" in r.url else None)
    return urls


def test_delegate_with_same_name_students_and_review_an_alias(server, browser):  # noqa: F811
    base, _ = server
    a = Session(browser, base, "same-a@example.test", MOBILE)
    b = Session(browser, base, "same-b@example.test", MOBILE)
    for client, suffix in [(a, "a"), (b, "b")]:
        assert client.ctx.request.post(base + "/auth/dev/login", data={
            "email": f"same-{suffix}@example.test", "name": "가상 한결",
        }).ok
    staff = Session(browser, base, "prof@test.ac.kr", {"width": 360, "height": 640}, service_workers="block")
    p = staff.page
    urls = track_directory(p)
    staff.go("/slots/new")
    p.locator(".registration-tabs").get_by_role("button", name="예약 등록").click()
    form = p.locator(".staff-booking-form")
    account = form.get_by_label("학생 계정 연결 (선택)", exact=True)
    expect(account).to_be_visible()
    p.wait_for_load_state("networkidle")
    capture(staff, "delegate-form")
    assert not urls
    account.fill("가상 한결")
    expect(form.locator(".student-option")).to_have_count(2)
    capture(staff, "delegate-search")
    form.get_by_role("button", name="가상 한결 same-b@example.test").click()
    expect(form.get_by_label("학생 이름 *", exact=True)).to_have_value("가상 한결")
    expect(form.locator(".selected-account")).to_contain_text("same-b@example.test")
    assert urls == [("POST", base + "/api/students/search")]
    name = form.get_by_label("학생 이름 *", exact=True)
    name.fill("한결 별칭")
    day = future_day(8)
    form.get_by_label("날짜", exact=True).fill(day.isoformat())
    form.get_by_label("시작", exact=True).fill("16:00")
    form.get_by_label("종료", exact=True).fill("16:30")
    save = form.get_by_role("button", name="예약 등록", exact=True)
    save.click()
    review = p.get_by_role("dialog", name="연결할 계정 확인")
    expect(review).to_contain_text("same-b@example.test")
    capture(staff, "delegate-confirm")
    review.get_by_role("button", name="취소", exact=True).click()
    assert request(b, "GET", "/api/bookings/mine") == []
    expect(name).to_have_value("한결 별칭")
    save.click()
    review.get_by_role("button", name="이 계정에 등록").click()
    staff.toast("예약을 등록했습니다")
    expect(form).to_have_count(0)
    assert request(a, "GET", "/api/bookings/mine") == []
    bookings = request(b, "GET", "/api/bookings/mine")
    assert len(bookings) == 1 and bookings[0]["applicant_name"] == "한결 별칭"
    b.page.reload()
    b.go("/my-bookings")
    expect(b.page.locator(".card.booked")).to_contain_text("16:00")
    for s in (staff, a, b):
        s.close()


def test_export_uses_only_confirmed_account_and_never_downloads_an_unfiltered_file_by_mistake(
        server, browser):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, "admin@test.ac.kr", {"width": 390, "height": 700}, service_workers="block")
    day = future_day(2)
    slots = request(staff, "POST", "/api/slots", {
        "start_date": str(day), "start_time": "10:00", "end_time": "11:00", "duration_minutes": 30,
    })["slot_ids"]
    for i, sid in enumerate(slots):
        student = Session(browser, base, f"export-{i}@example.test", PC)
        request(student, "POST", "/api/bookings", {
            "slot_id": sid, "applicant_name": f"가상 학생 {i}", "topic": f"상담 {i}", "student_number": "0123400",
        })
        student.close()
    p = staff.page
    urls = track_directory(p)
    files = []
    p.on("download", lambda download: files.append(download))
    staff.go("/staff/insights")
    panel = p.locator(".export-panel")
    panel.locator("summary").click()
    p.wait_for_load_state("networkidle")
    assert not urls
    panel.get_by_label("시작일", exact=True).fill(str(day))
    panel.get_by_label("종료일", exact=True).fill(str(day))
    account = panel.get_by_label("학생 계정 검색", exact=True)
    account.fill("export-0")
    expect(panel.locator(".student-option")).to_have_count(1)
    panel.get_by_role("link", name="CSV 다운로드").click()
    expect(panel.get_by_role("alert")).to_contain_text("학생")
    assert not files
    panel.locator(".student-option").click()
    expect(panel.locator(".selected-account")).to_be_in_viewport(ratio=1)
    assert panel.locator(".selected-account").bounding_box()["y"] >= p.locator(".topbar").bounding_box()["height"]
    capture(staff, "export-optional")
    assert urls == [("POST", base + "/api/students/search")]
    with p.expect_download() as event:
        panel.get_by_role("link", name="CSV 다운로드").click()
    path = event.value.path()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))
    assert len(rows) == 2 and rows[1][2] == "가상 학생 0"
    assert "0123400" not in str(rows) and "@example.test" not in str(rows)
    panel.get_by_role("button", name="선택 해제").click()
    panel.get_by_label("시작일", exact=True).fill("2020-01-01")
    panel.get_by_role("link", name="Excel 다운로드").click()
    expect(panel.get_by_role("alert")).to_contain_text("366일")
    assert len(files) == 1
    panel.get_by_role("button", name="최근 7일").click()
    dates = panel.locator("input[type=date]")
    start, end = (date.fromisoformat(value) for value in dates.evaluate_all("els => els.map(el => el.value)"))
    assert (end - start).days == 6
    p.route("**/api/exports/consultations?*", lambda r: r.fulfill(status=400, json={
        "error": "bad_request", "message": "최대 2,000건까지 내보낼 수 있습니다.",
    }), times=1)
    panel.get_by_role("link", name="Excel 다운로드").click()
    expect(panel.get_by_role("alert")).to_contain_text("2,000건")
    assert p.url.endswith("#/staff/insights")
    staff.errors = [e for e in staff.errors if "400" not in e]
    with p.expect_download() as file:
        panel.get_by_role("link", name="Excel 다운로드").click()
    assert file.value.suggested_filename.endswith(".xlsx")
    staff.close()


def test_switching_names_out_of_order_and_unresolved_search_never_assign_a_student(server, browser):  # noqa: F811
    base, _ = server
    dev = Session(browser, base, "admin@test.ac.kr", {"width": 360, "height": 640}, service_workers="block")
    p = dev.page
    dev.go("/slots/new")
    p.locator(".registration-tabs").get_by_role("button", name="예약 등록").click()
    form = p.locator(".staff-booking-form")
    name = form.get_by_label("학생 이름 *", exact=True)
    name.fill("직접 입력한 이름")
    search = form.get_by_label("학생 계정 연결 (선택)", exact=True)
    pending = []
    calls = []
    p.on("request", lambda r: calls.append(r.url) if r.url == base + "/api/bookings" else None)
    url = base + "/api/students/search"
    users = browser.new_context()
    for key, label in [("previous", "이전 계정"), ("new", "새 계정")]:
        assert users.request.post(base + "/auth/dev/login", data={
            "email": f"{key}@example.test", "name": label,
        }).ok
    users.close()
    p.route(url, lambda r: pending.append(r), times=1)
    with p.expect_request(url):
        search.fill("이전 계정")
    search.fill("새 계정")
    expect(form.locator(".student-option")).to_contain_text("새 계정")
    with p.expect_response(url) as previous:
        pending[0].continue_()
    assert previous.value.json()["items"][0]["name"] == "이전 계정"
    p.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    expect(form.locator(".student-option")).to_contain_text("새 계정")
    form.get_by_role("button", name="예약 등록", exact=True).click()
    expect(form.get_by_role("alert")).to_contain_text("검색어를 지워")
    search.press("Escape")
    expect(form).to_be_visible()
    expect(search).to_have_value("")
    expect(name).to_have_value("직접 입력한 이름")
    form.get_by_role("button", name="학생 목록 보기").click()
    form.get_by_role("button", name="학생 목록 닫기").click()
    expect(form.locator(".student-option")).to_have_count(0)
    form.get_by_label("날짜", exact=True).fill(str(future_day(14)))
    form.get_by_label("시작", exact=True).fill("13:50")
    form.get_by_label("종료", exact=True).fill("13:51")
    form.get_by_role("button", name="예약 등록", exact=True).click()
    expect(form.get_by_role("alert")).to_contain_text("5분")
    assert not calls
    dev.close()
