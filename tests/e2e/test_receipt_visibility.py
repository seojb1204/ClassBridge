"""A private receipt and the staff-only memo on the very same suggestion."""
import os

import pytest
from playwright.sync_api import expect

from tests.e2e.quality_helpers import capture, request
from tests.e2e.test_e2e import SHOTS, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def test_staff_memo_never_reaches_receipt_and_explicit_answer_does(server, browser):  # noqa: F811
    base, _ = server
    phone = {"width": 360, "height": 640}
    staff = Session(browser, base, "prof@test.ac.kr", {"width": 768, "height": 1024}, service_workers="block")
    guest = browser.new_context(viewport=phone, locale="ko-KR", service_workers="block")
    page = guest.new_page()
    urls = []
    page.on("request", lambda req: urls.append(req.url))
    page.goto(base + "/static/suggest.html")
    page.get_by_label("내용", exact=True).fill("상담실 안내 표지에 층수를 표시해 주세요.")
    page.get_by_role("button", name="익명으로 제출").click()
    receipt = page.get_by_label("내 건의 확인 링크").input_value()
    token = receipt.split("#receipt=")[1]
    page.get_by_role("link", name="내 건의 확인", exact=True).click()
    expect(page.get_by_text("처리 상태: 접수", exact=True)).to_be_visible()

    staff.go("/suggestions")
    card = staff.page.locator(".card").filter(has_text="안내 표지")
    card.get_by_role("button", name="내부 메모", exact=True).click()
    dialog = staff.page.get_by_role("dialog")
    expect(dialog).to_contain_text("교수자·관리자만")
    memo = "회의용 내부 검토 문구"
    dialog.locator("textarea").fill(memo)
    capture(staff, "internal-memo")
    dialog.locator(".primary").click()
    expect(card).to_contain_text(memo)
    with page.expect_response("**/api/suggestions/receipt") as reply:
        page.get_by_role("button", name="답변 새로고침").click()
    expect(page.get_by_text("처리 상태:", exact=False)).to_be_visible()
    assert memo not in reply.value.text(), "Staff memo reached the private receipt response"
    expect(page.locator("main")).not_to_contain_text(memo)
    expect(page.get_by_text("처리 상태: 검토 중", exact=True)).to_be_visible()
    card.get_by_role("button", name="확인 링크로 답변", exact=True).click()
    expect(dialog).to_contain_text("확인 링크를 가진 사람")
    dialog.locator("textarea").fill("상담실은 본관 3층입니다. 표지에 층수를 추가했습니다.")
    dialog.get_by_role("button", name="답변 등록", exact=True).click()
    expect(card).to_contain_text("본관 3층")
    capture(staff, "private-triage")
    page.get_by_role("button", name="답변 새로고침").click()
    expect(page.get_by_text("처리 상태: 답변 완료", exact=True)).to_be_visible()
    expect(page.locator("main")).to_contain_text("본관 3층")
    expect(page.locator("main")).not_to_contain_text(memo)
    expect(page.locator(".toast")).to_have_count(0)
    assert page.locator(".receipt-actions").evaluate("""row => {
      const [refresh, write] = [...row.children].map(el => el.getBoundingClientRect());
      return refresh.height >= 44 && write.height >= 44 && write.left - refresh.right >= 8;
    }""")
    page.screenshot(path=str(SHOTS / "private-receipt-360x640.png"))
    assert all(token not in url for url in urls)
    storage = page.evaluate("[JSON.stringify(localStorage),JSON.stringify(sessionStorage)]")
    assert all(token not in value for value in storage)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.go_back()
    expect(page.locator("main")).not_to_contain_text("본관 3층")
    expect(page.get_by_label("내용", exact=True)).to_be_visible()
    page.go_forward()
    expect(page.locator("main")).to_contain_text("본관 3층")
    sid = request(staff, "GET", "/api/suggestions")[0]["id"]
    request(staff, "POST", f"/api/suggestions/{sid}/trash")
    page.get_by_role("button", name="답변 새로고침").click()
    expect(page.get_by_role("alert")).to_contain_text("조회할 수 없습니다")
    expect(page.locator("main")).not_to_contain_text("본관 3층")
    guest.close()
    staff.close()


def test_invalid_or_changed_receipt_clears_private_text_even_with_late_response(server, browser):  # noqa: F811
    base, _ = server
    guest = browser.new_context(service_workers="block")
    p = guest.new_page()
    endpoint = base + "/api/suggestions/anonymous"
    links = []
    for name in ("첫 번째 질문", "두 번째 질문"):
        response = guest.request.post(endpoint, headers={"X-Anonymous-Submit": "1"},
                                      data={"category": "other", "content": name})
        assert response.status == 201
        links.append(base + "/static/suggest.html#receipt=" + response.json()["receipt_token"])
    pending = []
    p.route("**/api/suggestions/receipt", lambda route: pending.append(route), times=1)
    with p.expect_request("**/api/suggestions/receipt"):
        p.goto(links[0], wait_until="commit")
    p.goto(links[1], wait_until="commit")
    expect(p.locator("main")).to_contain_text("두 번째 질문")
    with p.expect_response("**/api/suggestions/receipt"):
        pending[0].continue_()
    p.wait_for_load_state("networkidle")
    expect(p.locator("main")).to_contain_text("두 번째 질문")
    expect(p.locator("main")).not_to_contain_text("첫 번째 질문")
    p.goto(base + "/static/suggest.html#receipt=invalid")
    expect(p.get_by_role("alert")).to_contain_text("확인 링크가 올바르지 않습니다")
    expect(p.locator("main")).not_to_contain_text("두 번째 질문")
    guest.close()
