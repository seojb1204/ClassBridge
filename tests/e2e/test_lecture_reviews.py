"""Keep the exact weeks reviewed by the professor even if an admin edits a different one."""
import os
from datetime import timedelta

import pytest
from playwright.sync_api import expect

from tests.conftest import future_day
from tests.e2e.quality_helpers import capture, go_to_day, request
from tests.e2e.test_e2e import MOBILE, PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def test_compare_lecture_and_recheck_every_week_on_cancel(server, browser):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, "prof@test.ac.kr", MOBILE)
    admin = Session(browser, base, "admin@test.ac.kr", PC)
    day = future_day()
    body = {"title": "주간 실습", "date": str(day), "start_time": "11:00", "end_time": "12:00", "location": "실습실"}
    rows = request(admin, "POST", "/api/lectures", {**body, "weeks": 3})
    path = f"/api/lectures/{rows[0]['id']}"
    go_to_day(staff, day)
    p = staff.page
    dialog = p.get_by_role("dialog")
    course = p.locator(f".week-grid .lecture[data-slot-id='{rows[0]['id']}']")
    course.click()
    title = dialog.get_by_label("강의명", exact=True)
    title.fill("현장 실습")
    request(admin, "PATCH", path, {**body, "title": "실습 특강"})
    dialog.get_by_role("button", name="강의 저장").click()
    expect(dialog.locator(".lecture-conflict")).to_contain_text("실습 특강")
    expect(title).to_have_value("현장 실습")
    dialog.get_by_role("button", name="내 입력 유지하고 검토").click()
    dialog.get_by_role("button", name="강의 저장").click()
    expect(dialog).to_have_count(0)
    expect(course).to_contain_text("현장 실습")

    def preview():
        course.click()
        dialog.get_by_label("삭제 범위").select_option("series")
        dialog.get_by_role("button", name="강의 삭제").click()
        expect(dialog.locator(".lecture-confirm li")).to_have_count(3)

    preview()
    capture(staff, "lecture-series")
    request(admin, "PATCH", f"/api/lectures/{rows[1]['id']}", {**body, "title": "둘째 주 발표",
                                                              "date": str(day + timedelta(days=7))})
    dialog.get_by_role("button", name="예, 삭제").click()
    staff.toast("강의 일정이 바뀌어 삭제하지 않았습니다")
    expect(dialog).to_have_count(0)
    assert len(request(admin, "GET", path + "/series")) == 3
    preview()
    expect(dialog).to_contain_text("둘째 주 발표")
    dialog.get_by_role("button", name="예, 삭제").click()
    expect(dialog).to_have_count(0)
    expect(course).to_have_count(0)
    staff.close()
    admin.close()
