"""Calendar values are literal KST times. Only typed shorthand can infer the afternoon."""
import os

import pytest
from playwright.sync_api import expect

from tests.conftest import future_day
from tests.e2e.quality_helpers import go_to_day, request
from tests.e2e.test_e2e import MOBILE, PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def test_a_selected_night_cell_cannot_turn_into_an_afternoon_reservation(server, browser):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, "prof@test.ac.kr", PC, service_workers="block")
    day = future_day(3)
    request(staff, "POST", "/api/lectures", {
        "date": str(day), "title": "새벽 실습", "start_time": "02:00", "end_time": "03:00",
    })
    go_to_day(staff, day)
    page = staff.page
    selected = page.locator(f"button[aria-label^='{day.month}월 {day.day}일 '][aria-label$='01:00 시간 선택']")
    selected.press("Enter")
    start = page.get_by_label("시작", exact=True)
    end = page.get_by_label("종료", exact=True)
    expect(start).to_have_value("01:00")
    expect(end).to_have_value("01:30")
    calls = []
    page.on("request", lambda r: calls.append(r.url) if r.method == "POST" and "/api/slots" in r.url else None)
    preview = page.get_by_role("button", name="등록 미리보기")
    preview.click()
    page.wait_for_load_state("networkidle")
    assert not calls
    expect(page.locator(".grid-form .notice")).to_contain_text("오전 8시")
    page.locator(".registration-tabs").get_by_role("button", name="강의", exact=True).click()
    expect(page.get_by_label("시작 (한국 시간)", exact=True)).to_have_value("01:00")
    page.locator(".registration-tabs").get_by_role("button", name="예약 등록", exact=True).click()
    expect(page.get_by_label("시작", exact=True)).to_have_value("01:00")
    page.locator(".registration-tabs").get_by_role("button", name="상담 시간", exact=True).click()
    start.fill("1시")
    end.fill("2시")
    preview.click()
    expect(page.get_by_role("dialog", name="상담 시간 등록 미리보기")).to_contain_text("오후 1:00~오후 2:00")
    assert len(calls) == 1
    staff.close()


@pytest.mark.parametrize("kind", ["consultation", "lecture"])
def test_repeat_picker_recovers_from_incomplete_and_out_of_range_years(server, browser, kind):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, "prof@test.ac.kr", MOBILE, service_workers="block")
    staff.go("/slots/new")
    page = staff.page
    if kind == "lecture":
        page.locator(".registration-tabs").get_by_role("button", name="강의").click()
        page.get_by_label("같은 요일로 총 몇 주", exact=False).fill("3")
    else:
        page.get_by_label("반복 방식", exact=True).select_option("weekly")
        page.get_by_label("총 몇 주", exact=True).fill("3")
    choices = page.locator(".repeat-dates")
    control = page.locator("#slot-create-panel input[type=date]")
    for value in ("", "0001-01-01", "10000-01-01", "1999-12-31", "2101-01-01", "2027-02-29", "2026-04-31"):
        control.evaluate("""(el, value) => {
          el.value = value;
          el.dispatchEvent(new Event("input", { bubbles: true }));
        }""", value)
        expect(choices).to_be_hidden(timeout=1000)
        assert control.evaluate("e => !e.validity.valid")
    control.fill(str(future_day(10)))
    choices.locator("summary").click()
    expect(choices.get_by_role("checkbox")).to_have_count(3)
    assert control.evaluate("e => e.validity.valid")
    staff.close()
