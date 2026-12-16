"""Optional local axe-core checks. Use a local script, never a CDN on the student page."""
import json
import os
from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests.conftest import future_day
from tests.e2e.quality_helpers import go_to_day, request
from tests.e2e.test_e2e import MOBILE, PC, SHOTS, Session, browser, server  # noqa: F401

AXE = os.getenv("CLASSBRIDGE_AXE")
pytestmark = pytest.mark.skipif(not (AXE and os.getenv("RUN_E2E")), reason="RUN_E2E 및 CLASSBRIDGE_AXE 필요")

SCAN = """async () => {
  await document.fonts.ready;
  const report = await axe.run(document, {
    runOnly: { type: "tag", values: ["wcag2a","wcag2aa","wcag21a","wcag21aa","wcag22aa"] },
    resultTypes: ["violations", "incomplete"],
  });
  return {
    violations: report.violations.map(({id, impact, nodes}) => ({ id, impact,
      nodes: nodes.map(node => ({ target: node.target, reason: node.failureSummary })) })),
    incomplete: report.incomplete.map(rule => rule.id),
    manual: report.incomplete.flatMap(rule => rule.nodes.map(node => ({
      id: rule.id, target: node.target, reason: node.failureSummary,
    }))),
    passed: report.passes.length,
  };
}"""


def inspect_views(page, views):
    page.add_init_script(path=Path(AXE).resolve())
    page.reload()
    issues = {}
    for name, visit in views:
        visit()
        # Only local UI with synthetic fixtures is scanned. Keep text/HTML out of the report.
        result = page.evaluate(SCAN)
        (SHOTS / f"accessibility-{name}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2),
                                                          encoding="utf-8")
        if result["violations"]:
            issues[name] = [(r["id"], len(r["nodes"]), r["nodes"][0]["target"]) for r in result["violations"]]
    return issues


def test_accessibility_of_student_staff_and_admin_journeys(server, browser):  # noqa: F811
    base, _ = server
    assert base.startswith("http://127.0.0.1:")
    prof = Session(browser, base, "prof@test.ac.kr", PC, service_workers="block")
    day = future_day()
    slots = request(prof, "POST", "/api/slots", {
        "start_date": str(day), "start_time": "09:00", "end_time": "11:00", "duration_minutes": 30,
    })["slot_ids"]
    slot = slots[0]
    survey = request(prof, "POST", "/api/surveys", {"title": "수업 개선 설문", "min_results": 1, "questions": [
        {"qtype": "scale5", "title": "일정 안내가 명확했나요?", "required": True},
        {"qtype": "long", "title": "자유 의견"}, {"qtype": "dropdown", "title": "학기", "options": ["봄", "가을"]},
    ]})
    sid = survey["id"]
    request(prof, "POST", f"/api/surveys/{sid}/publish")
    student = Session(browser, base, "scan@test.ac.kr", MOBILE, service_workers="block")
    admin = Session(browser, base, "admin@test.ac.kr", {"width": 768, "height": 1024}, service_workers="block")
    guest = browser.new_context()
    assert guest.request.post(base + "/api/suggestions/anonymous", headers={"X-Anonymous-Submit":"1"},
        data={"category":"other","content":"시간표 문의","title":"시간표","pin":"039182","is_public":False}).ok
    guest.close()
    ticket = request(student, "POST", "/api/support/tickets", {
        "category": "help", "title": "상담 이용 문의", "content": "처리 결과는 어디에서 확인하나요?",
    })
    issues = {}

    def open_dialog():
        student.page.locator(f".slot.open[data-slot-id='{slot}']").click()
        expect(student.page.get_by_role("dialog")).to_be_visible()

    def book():
        student.page.get_by_role("button", name="예약하기", exact=True).click()
        student.page.locator(".slot.mine").first.wait_for()
        student.go("/my-bookings")

    def writer():
        student.page.goto(base + "/static/suggest.html#write")
        student.page.locator(".suggestion-writer").wait_for()

    def student_week():
        student.page.get_by_role("button", name="달력형", exact=True).click()
        student.page.locator(".week-grid").wait_for()

    def student_list():
        student.page.get_by_role("button", name="목록형", exact=True).click()
        student.page.locator(".daily").wait_for()

    def small_timetable():
        prof.page.set_viewport_size({"width": 360, "height": 640})
        go_to_day(prof, day)
        prof.page.locator(".mobile-grid-wrap").wait_for()

    def day_picker():
        prof.page.locator(f"button.day-head[data-day='{day}']").click()
        prof.page.locator(".day-picker").wait_for()

    def new_slot():
        prof.page.keyboard.press("Escape")
        prof.page.locator(".day-picker").wait_for(state="detached")
        prof.page.get_by_role("link", name="+ 일정 등록").click()
        prof.page.locator(".grid-form").wait_for()

    def restore_width():
        prof.page.set_viewport_size(PC)
        prof.go("/bookings")

    def move_booking():
        prof.page.locator("tr[data-booking-id]").first.get_by_role("button", name="예약·상담 상세").click()
        prof.page.get_by_role("button", name="일정 조정", exact=True).click()
        prof.page.locator(".move-day-buttons button").first.wait_for()

    def leave_move():
        prof.page.keyboard.press("Escape")
        prof.page.locator(".move-form").wait_for(state="detached")
        prof.go("/announcement")

    def staff_booking():
        prof.page.get_by_role("button", name="예약 등록", exact=True).click()
        prof.page.locator(".staff-booking-form").wait_for()

    def edit_empty_slot():
        prof.page.keyboard.press("Escape")
        prof.page.locator(f'.slot[data-slot-id="{slots[1]}"]').click()
        prof.page.locator(".slot-edit").wait_for()

    def existing_booking():
        prof.page.get_by_role("button", name="이 시간에 예약 등록").click()
        prof.page.locator(".selected-slot").wait_for()

    def go(s, path):
        return lambda: s.go(path)

    issues.update(inspect_views(student.page, [
        ("student", go(student, "/booking")), ("week", student_week), ("list", student_list),
        ("booking", open_dialog), ("mine", book),
        ("survey", go(student, f"/surveys/take/{sid}")), ("help", go(student, "/help")),
        ("ticket", go(student, "/help/new")), ("writer", writer),
    ]))
    issues.update(inspect_views(prof.page, [
        ("timetable", lambda: go_to_day(prof, day)), ("timetable-mobile", small_timetable),
        ("day", day_picker), ("create", new_slot), ("delegated", staff_booking), ("slot-edit", edit_empty_slot),
        ("existing-booking", existing_booking), ("bookings", restore_width),
        ("move", move_booking), ("announcement", leave_move), ("notes", go(prof, "/staff/insights")),
        ("edit", go(prof, "/surveys/edit/new")), ("suggestions", go(prof, "/suggestions")),
        ("inbox", go(prof, "/inbox")), ("personal", go(prof, "/personal")),
    ]))
    issues.update(inspect_views(admin.page, [
        ("admin", go(admin, "/admin/users")), ("settings", go(admin, "/admin/settings")),
        ("history", go(admin, "/admin/audit")), ("support-inbox", go(admin, "/help/inbox")),
        ("support", go(admin, f"/help/inbox/{ticket['id']}")),
    ]))
    guest = browser.new_context(viewport=MOBILE, service_workers="block")
    page = guest.new_page()
    page.goto(base)
    issues.update(inspect_views(page, [("login", lambda: page.locator(".login-box").wait_for())]))
    guest.close()
    for actor in (student, prof, admin):
        actor.close()
    assert not issues, json.dumps(issues, ensure_ascii=False, indent=2)
