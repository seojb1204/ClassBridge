"""Private help threads in isolated browser contexts."""
import os

import pytest
from playwright.sync_api import expect

from tests.e2e.quality_helpers import capture, request
from tests.e2e.test_e2e import MOBILE, PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def create(student, title):
    return request(student, "POST", "/api/support/tickets", {
        "category": "help", "title": title, "content": "예약 시간을 어떻게 바꾸나요?", "page_path": "/my-bookings",
    })["id"]


def test_status_save_keeps_reply_and_detects_reopened_thread(server, browser):  # noqa: F811
    base, _ = server
    student = Session(browser, base, "reopen@example.test", {"width": 360, "height": 640})
    dev = Session(browser, base, "admin@test.ac.kr", {"width": 768, "height": 1024})
    sid = create(student, "예약을 변경하고 싶어요")
    path = f"/api/support/tickets/{sid}"
    dev.go(f"/help/inbox/{sid}")
    p = dev.page
    reply = p.get_by_label("개발자 답변", exact=True)
    draft = "내 예약에서 취소 없이 시간 변경을 눌러 주세요."
    reply.fill(draft)
    status = p.get_by_label("처리 상태", exact=True)
    status.select_option("reviewing")
    p.get_by_role("button", name="상태 저장").click()
    expect(p.locator(".badge.reviewing")).to_be_visible()
    expect(reply).to_have_value(draft, timeout=1800)
    status.select_option("completed")
    p.get_by_role("button", name="상태 저장").click()
    expect(p.locator(".badge.completed")).to_be_visible()
    expect(reply).to_have_value(draft)
    student.go(f"/help/tickets/{sid}")
    sp = student.page
    sp.get_by_label("추가 내용", exact=True).fill("마감 전에 변경해야 하나요?")
    sp.get_by_role("button", name="추가 내용 보내기").click()
    expect(sp.locator(".badge.received")).to_be_visible()
    expect(sp.locator(".support-thread")).to_contain_text("마감 전에")
    capture(student, "support-reopened")
    p.get_by_role("button", name="답변 보내기").click()
    expect(p.locator(".support-changed")).to_contain_text("새로운 내용")
    expect(p.locator(".support-thread")).to_contain_text("마감 전에")
    expect(reply).to_have_value(draft)
    current = request(dev, "GET", path + "?inbox=true")
    assert len(current["messages"]) == 2 and current["status"] == "received"
    capture(dev, "support-reply")
    reply.fill(draft + " 마감 전에 변경할 수 있습니다.")
    p.get_by_role("button", name="답변 보내기").click()
    expect(p.locator(".support-thread")).to_contain_text("마감 전에 변경할 수 있습니다.")
    expect(reply).to_have_value("")
    sp.reload()
    expect(sp.locator(".support-thread")).to_contain_text("마감 전에 변경할 수 있습니다.")
    expect(sp.locator(".badge.reviewing")).to_be_visible()
    for s in (student, dev):
        storage = s.page.evaluate("[JSON.stringify(localStorage), JSON.stringify(sessionStorage)]")
        assert all(draft not in value for value in storage)
        s.close()


def test_leaving_before_thread_load_must_not_mark_read(server, browser):  # noqa: F811
    base, _ = server
    student = Session(browser, base, "late@example.test", MOBILE, service_workers="block")
    dev = Session(browser, base, "admin@test.ac.kr", PC, service_workers="block")
    sid = create(student, "나중에 읽을 문의")
    path = f"/api/support/tickets/{sid}?inbox=true"
    p = dev.page
    previous = []
    p.route(base + path, lambda route: previous.append(route), times=1)
    with p.expect_request(base + path):
        p.goto(f"{base}/#/help/inbox/{sid}", wait_until="commit")
    dev.go("/help/inbox")
    with p.expect_response(base + path):
        previous[0].continue_()
    p.wait_for_load_state("networkidle")
    assert request(dev, "GET", path)["unread"]
    expect(p.locator(".support-thread")).to_have_count(0)
    p.get_by_label("미확인만").check()
    card = p.locator("article").filter(has_text="나중에 읽을 문의")
    expect(card).to_contain_text("미확인")
    expect(p.locator(".support-list article:not(:has(.booked))")).to_have_count(0)
    capture(dev, "support-unread")
    card.get_by_role("link").click()
    expect(p.locator("body")).to_have_attribute("data-ready", f"/help/inbox/{sid}")
    assert request(dev, "GET", path)["unread"] is False
    p.get_by_role("link", name="목록으로").click()
    expect(p.get_by_label("미확인만")).to_be_checked()
    expect(p.locator(".support-results:not([aria-busy])")).to_be_visible()
    expect(card).to_have_count(0)
    student.close()
    dev.close()


def test_one_badge_read_per_destination_and_preserve_missing_source(server, browser):  # noqa: F811
    base, _ = server
    s = Session(browser, base, "counts@example.test", MOBILE, service_workers="block")
    p = s.page
    calls = []
    p.on("request", lambda r: calls.append(r.url) if r.url.endswith("/api/support/counts") else None)
    for target in ("/my-bookings", "/help", "/help/mine"):
        calls.clear()
        s.go(target)
        p.wait_for_load_state("networkidle")
        assert len(calls) <= 1
    s.go("/help/new")
    expect(p.locator("form code")).to_have_text("#/my-bookings")
    s.close()


def test_reserved_list_does_not_wait_for_help_counter(server, browser):  # noqa: F811
    base, _ = server
    s = Session(browser, base, "slow-counter@example.test", MOBILE, service_workers="block")
    pending = []
    p = s.page
    p.route("**/api/support/counts", lambda route: pending.append(route), times=1)
    with p.expect_request("**/api/support/counts"):
        p.goto(base + "/#/my-bookings", wait_until="commit")
    expect(p.locator("main")).to_contain_text("예약 내역이 없습니다.", timeout=2000)
    pending[0].fulfill(json={"mine": 1, "inbox": 0})
    expect(p.locator("main")).to_contain_text("문의 답변·상태 변경 1건")
    s.close()


def test_failed_read_and_detail_retry_do_not_duplicate_sent_messages(server, browser):  # noqa: F811
    base, _ = server
    student = Session(browser, base, "network-help@example.test", MOBILE, service_workers="block")
    dev = Session(browser, base, "admin@test.ac.kr", {"width": 360, "height": 640}, service_workers="block")
    sid = create(student, "모바일 문의")
    path = f"/api/support/tickets/{sid}"
    for message in ("화면을 확인했습니다", "추가 질문입니다", "마지막 질문입니다"):
        request(student, "POST", path + "/messages", {"content": message})
    p = dev.page
    p.route(base + path + "/read?inbox=true", lambda r: r.fulfill(status=503, json={}), times=1)
    dev.go(f"/help/inbox/{sid}")
    expect(p.locator(".support-thread")).to_contain_text("마지막 질문입니다")
    assert request(dev, "GET", path + "?inbox=true")["unread"]
    with p.expect_response(base + path + "/read?inbox=true"):
        p.get_by_role("button", name="읽음 표시 다시 시도").click()
    assert not request(dev, "GET", path + "?inbox=true")["unread"]
    p.get_by_role("button", name="최근 메시지로").click()
    jump = p.get_by_role("button", name="최근 메시지로").bounding_box()
    save = p.get_by_role("button", name="상태 저장").bounding_box()
    assert jump["y"] >= save["y"] + save["height"] + 8
    expect(p.locator(".support-thread section").last).to_be_focused()
    p.route(base + path + "?inbox=true", lambda r: r.fulfill(status=503, json={}), times=1)
    reply = p.get_by_label("개발자 답변", exact=True)
    reply.fill("다시 보내지 않아도 됩니다.")
    send = p.get_by_role("button", name="답변 보내기")
    send.click()
    expect(p.get_by_role("alert")).to_contain_text("메시지를 보냈습니다.")
    expect(reply).to_have_value("")
    expect(send).to_be_disabled()
    capture(dev, "support-retry")
    reply.fill("이후 새로운 입력")
    p.get_by_role("button", name="대화 다시 불러오기").click()
    expect(reply).to_have_value("이후 새로운 입력")
    expect(send).to_be_enabled()
    expect(p.locator(".support-thread")).to_contain_text("다시 보내지 않아도 됩니다.")
    assert len(request(student, "GET", path)["messages"]) == 5
    dev.errors = [e for e in dev.errors if "503" not in e]
    student.close()
    dev.close()
