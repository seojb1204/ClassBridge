"""The browser must not confirm an operation on a captive portal or a lost response."""
import os

import pytest
from playwright.sync_api import expect

from tests.conftest import future_day
from tests.e2e.quality_helpers import capture, request
from tests.e2e.test_e2e import MOBILE, PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def portal(route):
    route.fulfill(status=200, content_type="text/html", body="<html>Network login</html>")


def test_note_requires_the_same_booking_and_text_or_a_fresh_read(server, browser):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, "prof@test.ac.kr", PC, service_workers="block")
    booking = request(staff, "POST", "/api/bookings", {
        "start_at": f"{future_day(5)}T15:00:00+09:00", "end_at": f"{future_day(5)}T15:30:00+09:00",
        "applicant_name": "가상학생 온유",
    })
    page = staff.page
    staff.go("/bookings")
    row = page.locator(f'tr[data-booking-id="{booking["id"]}"]')
    row.get_by_role("button", name="예약·상담 상세").click()
    path = f"/api/bookings/{booking['id']}/note"
    note = page.get_by_label("교수자 상담 기록", exact=True)
    save = page.get_by_role("button", name="기록 저장", exact=True)
    draft = "진로 상담 후 다음 학기에 진행 상황을 확인하기로 함"
    note.fill(draft)
    writes = []
    page.on("request", lambda r: writes.append(r.url) if r.method == "PUT" and r.url.endswith(path) else None)
    def respond(value):
        return lambda route: route.fulfill(json=value)

    for n, reply in enumerate([{}, dict(booking, id=booking["id"] + 1, professor_note=draft), booking], 1):
        page.route("**" + path, respond(reply), times=1)
        save.click()
        expect(page.locator(".toast-error")).to_contain_text("작성한 내용", timeout=2500)
        expect(page.locator(".toast-success")).to_have_count(0)
        expect(note).to_have_value(draft)
        assert request(staff, "GET", path)["note"] == "" and len(writes) == n
        page.locator(".toast-error").click()

    # Deliberately leave the reply pending after a real commit. The client
    # must release its editor and confirm the fresh note without a second PUT.
    page.clock.install()
    def stalled_response(route):
        # Firefox may emit the request event before the route intercepts it.
        assert route.fetch().status == 200
        expect(save).to_be_disabled()
        page.clock.fast_forward(20_100)

    page.route("**" + path, stalled_response, times=1)
    save.click()
    staff.toast("상담 기록을 저장했습니다.")
    expect(save).to_be_enabled()
    expect(note).to_have_value(draft)
    assert request(staff, "GET", path)["note"] == draft and len(writes) == 4
    note.fill("다음 학기 중간 점검 완료")
    save.click()
    staff.toast("상담 기록을 저장했습니다.")
    assert request(staff, "GET", path)["note"] == "다음 학기 중간 점검 완료"
    staff.close()


def test_session_load_timeout_can_be_retried_without_a_second_login(server, browser):  # noqa: F811
    base, _ = server
    s = Session(browser, base, "stall@test.ac.kr", MOBILE, service_workers="block")
    page = s.page
    page.clock.install()
    page.route("**/api/me", lambda route: None, times=1)
    with page.expect_request(base + "/api/me"):
        page.reload(wait_until="commit")
    page.clock.fast_forward(20_100)
    expect(page.get_by_role("alert")).to_contain_text("응답이 늦어")
    page.get_by_role("button", name="다시 시도").click()
    expect(page.get_by_role("link", name="내 예약")).to_be_visible()
    s.close()


@pytest.mark.parametrize("malformed", ["html", "empty", "object"])
def test_session_never_shows_an_empty_screen_on_invalid_success(server, browser, malformed):  # noqa: F811
    base, _ = server
    s = Session(browser, base, "signin-check@test.ac.kr", MOBILE, service_workers="block")
    page = s.page
    response = {"html": portal, "empty": lambda r: r.fulfill(status=204), "object": lambda r: r.fulfill(json={})}
    page.route("**/api/me", response[malformed], times=1)
    page.reload()
    expect(page.get_by_role("alert")).to_contain_text("응답을 확인할 수 없습니다", timeout=2500)
    expect(page.locator("#nav a")).to_have_count(0)
    page.get_by_role("button", name="다시 시도").click()
    expect(page.get_by_role("link", name="내 예약")).to_be_visible()
    s.close()


def test_booking_is_only_confirmed_with_an_acknowledgement_or_a_fresh_read(server, browser):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, "prof@test.ac.kr", PC, service_workers="block")
    slots = request(staff, "POST", "/api/slots", {
        "start_date": str(future_day(2)), "start_time": "10:00", "end_time": "11:00", "duration_minutes": 30,
    })["slot_ids"]
    student = Session(browser, base, "uncertain@test.ac.kr", MOBILE, service_workers="block")
    page = student.page
    attempts = []
    page.on("request", lambda r: attempts.append(r.url) if r.url == base + "/api/bookings" and r.method == "POST"
            else None)
    topic = "처리 여부 확인이 필요한 상담"
    save = page.get_by_role("button", name="예약하기", exact=True)
    choose = page.locator(f".slot.open[data-slot-id='{slots[0]}']")
    for n, respond in enumerate([
        portal, lambda r: r.fulfill(status=204),
        lambda r: r.fulfill(json={"id": 17, "status": "booked", "slot": {"id": slots[1]}}),
    ], 1):
        page.route("**/api/bookings", respond, times=1)
        choose.click()
        if n == 1:
            page.locator(".modal textarea").fill(topic)
        expect(page.locator(".modal textarea")).to_have_value(topic)
        save.click()
        expect(page.locator(".booking-draft")).to_be_visible(timeout=2500)
        expect(page.locator(".toast-success")).to_have_count(0)
        expect(page.locator(".toast-error").last).to_contain_text("현재 내역에 예약이 없습니다")
        assert request(student, "GET", "/api/bookings/mine") == []
        assert len(attempts) == n
        page.locator(".toast-error").last.click()

    def lost_after_commit(route):
        assert route.fetch().status == 201
        # The application committed, but the browser only saw a broken reply from the network.
        route.fulfill(status=200, content_type="application/json", body='{"id":')

    page.route("**/api/bookings", lost_after_commit, times=1)
    choose.click()
    expect(page.locator(".modal textarea")).to_have_value(topic)
    save.click()
    expect(page.locator(".booking-active")).to_contain_text("10:00")
    expect(page.locator(".toast-info")).to_contain_text("예약 내역에서 선택한 시간")
    expect(page.locator(".booking-draft")).to_have_count(0)
    expect(page.locator(".toast-success")).to_have_count(0)
    rows = request(student, "GET", "/api/bookings/mine")
    assert [(row["slot"]["id"], row["topic"]) for row in rows] == [(slots[0], topic)]
    assert len(attempts) == 4
    page.locator(".booking-active a").click()
    card = page.locator(".card.booking.booked")
    expect(card).to_contain_text("10:00")
    # A 200 HTML response from an intermediary is not a cancellation either.
    cancel_path = f"/api/bookings/{rows[0]['id']}/cancel"
    cancellations = []

    def cancellation(route):
        cancellations.append(route.request.url)
        if len(cancellations) == 1:
            return portal(route)
        assert len(cancellations) == 2
        assert route.fetch().status == 200
        route.fulfill(status=204)

    # Keep interception active through both immediately following reconciliation
    # reads. Removing a one-shot handler can race the next browser request.
    page.route("**" + cancel_path, cancellation)
    card.get_by_role("button", name="예약 취소").click()
    page.get_by_role("dialog").get_by_role("button", name="예약 취소", exact=True).click()
    expect(page.locator(".toast-error").last).to_contain_text("예약이 남아 있습니다")
    expect(page.locator(".toast")).to_have_count(1)
    expect(page.locator(".toast")).to_contain_text("취소가 확인되지 않았습니다")
    expect(page.locator(".toast-success")).to_have_count(0)
    expect(card).to_contain_text("예약됨")
    assert request(student, "GET", "/api/bookings/mine")[0]["status"] == "booked"
    assert cancellations == [base + cancel_path]
    capture(student, "check-booking")
    page.locator(".toast").click()

    card.get_by_role("button", name="예약 취소").click()
    with page.expect_response(lambda r: r.url.endswith(cancel_path), timeout=5000) as cancelled:
        page.get_by_role("dialog").get_by_role("button", name="예약 취소", exact=True).click()
    assert cancelled.value.status == 204
    expect(page.locator(".card.booking.cancelled")).to_be_visible()
    expect(page.locator(".toast-info")).to_contain_text("예약 내역에서 취소를 확인했습니다")
    assert request(student, "GET", "/api/bookings/mine")[0]["status"] == "cancelled"
    assert cancellations == [base + cancel_path] * 2
    student.close()
    staff.close()


def test_old_refresh_cannot_restore_an_already_cancelled_booking(server, browser):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, "prof@test.ac.kr", PC, service_workers="block")
    student = Session(browser, base, "fresh@test.ac.kr", MOBILE, service_workers="block")
    page = student.page
    slot = request(staff, "POST", "/api/slots", {
        "start_date": str(future_day(4)), "start_time": "13:00", "end_time": "14:00", "duration_minutes": 30,
    })["slot_ids"][0]
    request(student, "POST", "/api/bookings", {"slot_id": slot})
    before = request(student, "GET", "/api/bookings/mine")
    student.go("/my-bookings")
    pending = []
    path = base + "/api/bookings/mine"
    page.route(path, lambda r: pending.append(r), times=1)
    with page.expect_request(path):
        page.evaluate("dispatchEvent(new Event('online'))")
    page.get_by_role("button", name="예약 취소", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="예약 취소", exact=True).click()
    expect(page.locator(".booking.cancelled")).to_be_visible()
    with page.expect_response(path) as stale:
        pending[0].fulfill(json=before)
    assert stale.value.json()[0]["status"] == "booked"
    page.evaluate("() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))")
    expect(page.locator(".booking.cancelled")).to_be_visible()
    expect(page.get_by_role("button", name="예약 취소")).to_have_count(0)
    assert request(student, "GET", "/api/bookings/mine")[0]["status"] == "cancelled"
    student.close()
    staff.close()
