"""A lecturer and admin share an editor; students respond anonymously."""
import os
import re

import pytest
from openpyxl import load_workbook
from playwright.sync_api import expect

from tests.e2e.quality_helpers import capture, request
from tests.e2e.test_e2e import MOBILE, PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


def test_faculty_response_threshold_and_closed_title_change(server, browser):  # noqa: F811
    base, _ = server
    admin = Session(browser, base, "admin@test.ac.kr", PC, service_workers="block")
    prof = Session(browser, base, "prof@test.ac.kr", {"width": 768, "height": 1024}, service_workers="block")
    request(admin, "PUT", "/api/admin/settings", {"survey_min_results": 2})
    prof.go("/surveys/edit/new")
    page = prof.page
    expect(page.locator('input[type="number"]')).to_have_value("2")
    page.locator(".title-input").fill("상담 시간 만족도")
    page.locator(".add-q").click()
    page.locator(".q-title").fill("더 필요한 상담 시간은 언제인가요?")
    page.locator(".q-card .check").click()
    remove = page.get_by_role("button", name="1번 문항 삭제", exact=True)
    assert remove.bounding_box()["height"] >= 44
    remove.click()
    expect(page.locator(".q-title")).to_have_count(0)
    page.get_by_role("button", name="삭제 되돌리기").click()
    expect(page.locator(".q-title")).to_have_value("더 필요한 상담 시간은 언제인가요?")
    expect(page.locator(".q-card .check input")).to_be_checked()
    expect(page.locator("main")).not_to_contain_text("null")
    assert page.locator('input[type="datetime-local"]').first.bounding_box()["width"] >= 240
    capture(prof, "survey-draft")
    page.get_by_role("button", name="초안 저장", exact=True).click()
    page.wait_for_url(re.compile(r".*/surveys/edit/\d+$"))
    sid = page.url.rsplit("/", 1)[1]
    path = f"/api/surveys/{sid}"
    page.get_by_role("button", name="게시", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="게시", exact=True).click()
    expect(page.get_by_role("button", name="설문 종료")).to_be_visible()
    for i, content in enumerate(["점심 시간", "오후 세 시"]):
        student = Session(browser, base, f"survey-{i}@example.test", MOBILE)
        student.go("/surveys")
        student.page.locator(".card").filter(has_text="상담 시간 만족도").get_by_text("응답하기").click()
        form = student.page.locator(".survey-form")
        form.get_by_role("button", name="제출").click()
        expect(form.get_by_role("alert")).to_contain_text("필수 문항 1개")
        capture(student, "survey-required")
        form.locator("textarea").fill(content)
        form.get_by_role("button", name="제출").click()
        expect(student.page.locator(".notice.success")).to_be_visible()
        student.page.reload()
        expect(student.page.locator("main")).to_contain_text("이미 참여한 설문")
        student.close()
        admin.go(f"/surveys/results/{sid}")
        if i == 0:
            expect(admin.page.locator(".notice")).to_contain_text("2건 이상")
            expect(admin.page.locator("main")).not_to_contain_text(content)
            expect(admin.page.get_by_role("link", name="엑셀 다운로드")).to_have_count(0)
            capture(admin, "survey-threshold")
        else:
            admin.page.reload()
            expect(admin.page.locator(".texts li")).to_have_count(2)
            expect(admin.page.locator("main")).not_to_contain_text("@example.test")
            with admin.page.expect_download() as file:
                admin.page.get_by_role("link", name="엑셀 다운로드").click()
            assert file.value.suggested_filename.startswith(f"survey-{sid}-")
            with file.value.path().open("rb") as stream:
                rows = list(load_workbook(stream)["응답"].values)
            assert {row[0] for row in rows[1:]} == {"점심 시간", "오후 세 시"}
    page.get_by_role("button", name="설문 종료").click()
    page.get_by_role("dialog").get_by_role("button", name="종료", exact=True).click()
    expect(page.get_by_role("button", name="설문 종료")).to_have_count(0)
    expect(page.locator(".q-title")).to_be_disabled()
    page.locator(".title-input").fill("상담 시간 만족도 (마감)")
    page.get_by_role("button", name="변경 저장").click()
    expect(page.locator(".toast-success").filter(has_text="저장했습니다")).to_be_visible()
    data = request(prof, "GET", path)
    assert data["status"] == "closed" and data["title"].endswith("(마감)")
    assert request(prof, "GET", path + "/results")["response_count"] == 2
    admin.close()
    prof.close()


def test_draft_cannot_be_published_over_another_edit(server, browser):  # noqa: F811
    base, _ = server
    admin = Session(browser, base, "admin@test.ac.kr", PC)
    prof = Session(browser, base, "prof@test.ac.kr", {"width": 360, "height": 640})
    item = request(admin, "POST", "/api/surveys", {
        "title": "초기 설문", "questions": [{"title": "의견", "qtype": "long"}],
    })
    path = f"/api/surveys/{item['id']}"
    prof.go(f"/surveys/edit/{item['id']}")
    p = prof.page
    p.locator(".title-input").fill("교수자 작성 중")
    request(admin, "PATCH", path, {"title": "관리자가 수정한 제목"})
    p.get_by_role("button", name="게시", exact=True).click()
    p.get_by_role("dialog").get_by_role("button", name="게시", exact=True).click()
    expect(p.locator(".survey-conflict")).to_contain_text("관리자가 수정한 제목")
    expect(p.locator(".title-input")).to_have_value("교수자 작성 중")
    data = request(prof, "GET", path)
    assert data["status"] == "draft" and data["title"] == "관리자가 수정한 제목"
    capture(prof, "survey-conflict")
    p.get_by_role("button", name="최신 설문 불러오기").click()
    expect(p.locator(".title-input")).to_have_value("관리자가 수정한 제목")
    admin.close()
    prof.close()
