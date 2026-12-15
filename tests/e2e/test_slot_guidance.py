"""Public instructions apply only to the reviewed dates. They are separate from private staff notes."""
import os
from datetime import timedelta

import pytest
from playwright.sync_api import expect

from tests.conftest import future_day
from tests.e2e.quality_helpers import capture, request
from tests.e2e.test_e2e import MOBILE, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def test_one_instruction_reaches_the_right_students_across_repeated_dates(server, browser):  # noqa: F811
    base, _ = server
    prof = Session(browser, base, "prof@test.ac.kr", {"width": 360, "height": 640}, service_workers="block")
    p = prof.page
    prof.go("/slots/new")
    form = p.locator("#slot-create-panel .grid-form")
    day = future_day(2)
    form.get_by_label("날짜(시작일)", exact=True).fill(str(day))
    form.get_by_label("반복 방식", exact=True).select_option("weekly")
    form.get_by_label("총 몇 주", exact=True).fill("3")
    form.locator(".repeat-dates summary").click()
    form.get_by_label(f"{day + timedelta(days=7)} 제외").check()
    form.locator(".slot-guidance summary").click(timeout=3000)
    instructions = "포트폴리오를 준비해 주세요.\n상담실 앞에서 대기해 주세요."
    form.get_by_label("학생 안내", exact=True).fill(instructions)
    form.get_by_role("button", name="등록 미리보기").click()
    review = p.get_by_role("dialog", name="상담 시간 등록 미리보기")
    expect(review).to_contain_text("포트폴리오")
    expect(review).to_contain_text("학생에게 공개")
    expect(review.get_by_role("button", name="등록 확정")).to_be_in_viewport(ratio=1)
    capture(prof, "shared-instructions")
    review.get_by_role("button", name="등록 확정").click()
    prof.toast("8개 등록")
    rows = request(prof, "GET", f"/api/slots?start={day}&days=21")
    assert len(rows) == 8 and all(row["note"] == instructions for row in rows)
    assert request(prof, "GET", f"/api/slots?start={day + timedelta(days=7)}&days=1") == []
    slot = rows[0]["id"]
    p.locator(f'.slot.open[data-slot-id="{slot}"]').click()
    edit = p.get_by_role("dialog", name="상담 시간 수정")
    expect(edit.locator("textarea")).to_have_value(instructions)
    edit.get_by_label("장소", exact=True).fill("자료실")
    edit.get_by_role("button", name="저장", exact=True).click()
    expect(edit).to_have_count(0)
    student = Session(browser, base, "instructions@test.ac.kr", MOBILE, service_workers="block")
    page = student.page
    page.locator(f'.slot.open[data-slot-id="{slot}"]').click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("자료실")
    assert dialog.locator(".student-instructions").inner_text() == instructions
    capture(student, "student-instructions")
    dialog.get_by_role("button", name="예약하기").click()
    student.toast("예약이 완료되었습니다.")
    page.locator(".slot.mine").click()
    expect(page.get_by_role("dialog")).to_contain_text("상담실 앞에서")
    page.keyboard.press("Escape")
    student.go("/my-bookings")
    expect(page.locator(".booking.booked")).to_contain_text("포트폴리오")
    assert request(student, "GET", "/api/bookings/mine")[0]["slot"]["note"] == instructions
    student.close()
    prof.close()
