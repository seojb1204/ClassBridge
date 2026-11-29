"""Professor's durable inbox works without browser push registration."""
import os

import pytest

from tests.e2e.test_e2e import MOBILE, PC, Session, browser, server  # noqa: F401

pytestmark = pytest.mark.skipif(not os.getenv("RUN_E2E"), reason="RUN_E2E 미설정")


@pytest.mark.parametrize("viewport", [PC, MOBILE])
def test_professor_inbox_read_and_refresh(server, browser, viewport):  # noqa: F811
    base, _ = server
    prof = Session(browser, base, "prof@test.ac.kr", viewport, service_workers="block")
    calls = []
    item = {"id": 1, "kind": "created", "title": "새 상담 예약", "body": "예약 관리에서 확인하세요.",
            "url": "#/bookings", "created_on": "2026-11-13", "arrived_at": "2026-11-13T10:02:43+09:00", "read": False}
    def inbox(route):
        calls.append(route.request.method)
        if route.request.method == "PUT":
            item["read"] = True
            route.fulfill(json={"ok": True})
        else:
            route.fulfill(json={"items": [item], "unread": int(not item["read"])})
    prof.page.route("**/api/inbox**", inbox)
    prof.go("/inbox")
    prof.page.get_by_role("heading", name="내 알림", exact=True).wait_for()
    prof.page.get_by_text("읽지 않은 알림 1건", exact=True).wait_for()
    prof.page.get_by_label("알림 시각 2026-11-13 10:02 (한국시간)", exact=True).wait_for()
    prof.page.locator(".inbox-row-link").first.click()
    prof.page.wait_for_url("**/#/bookings")
    prof.go("/inbox")
    prof.page.get_by_text("읽지 않은 알림 0건", exact=True).wait_for()
    assert calls.count("PUT") == 1
    assert prof.page.locator("body").evaluate("e => e.scrollWidth <= innerWidth")
    prof.page.evaluate("window.dispatchEvent(new Event('focus'))")
    assert prof.page.locator(".inbox-item.is-read").count() == 1
    prof.ctx.close()


@pytest.mark.parametrize('email', ['prof@test.ac.kr', 'admin@test.ac.kr'])
@pytest.mark.parametrize('viewport', [PC, MOBILE])
def test_header_bell_is_accessible_and_preserves_more(server, browser, viewport, email):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, email, viewport, service_workers='block')
    calls = []
    item = {'id': 1, 'kind': 'created', 'title': '새 상담 예약', 'body': '예약 관리에서 확인하세요.',
            'url': '#/bookings', 'created_on': '2026-11-13', 'arrived_at': '2026-11-13T00:05:59+09:00', 'read': False}
    def inbox(route):
        calls.append(route.request.method)
        if route.request.method == 'PUT':
            item['read'] = True
            route.fulfill(json={'ok': True})
        else:
            route.fulfill(json={'items': [item], 'unread': int(not item['read'])})
    staff.page.route('**/api/inbox**', inbox)
    staff.page.reload()
    bell = staff.page.get_by_role('button', name='알림 열기, 읽지 않은 알림 1건', exact=True)
    bell.wait_for()
    bell.click()
    panel = staff.page.get_by_role('region', name='알림 모아보기')
    panel.get_by_text('새 상담 예약', exact=True).wait_for()
    panel.get_by_label('알림 시각 2026-11-13 00:05 (한국시간)', exact=True).wait_for()
    panel.locator('.inbox-row-link').first.click()
    staff.page.wait_for_url('**/#/bookings')
    # URL changes before the asynchronous route/header render completes.
    staff.page.wait_for_selector('body[data-ready="/bookings"]', state='attached')
    staff.page.get_by_role('button', name='알림 열기', exact=True).click()
    staff.page.get_by_role('button', name='알림 열기', exact=True).wait_for()
    panel.get_by_role('button', name='닫기', exact=True).focus()
    staff.page.keyboard.press('Escape')
    assert staff.page.locator('#inbox-popover').is_hidden()
    assert staff.page.locator('.inbox-bell').evaluate('e => e === document.activeElement')
    assert staff.page.locator('body').evaluate('e => e.scrollWidth <= innerWidth')
    assert calls.count('PUT') == 1
    if viewport == MOBILE:
        button_box = staff.page.locator('.inbox-bell').bounding_box()
        assert button_box['y'] < 70 and button_box['x'] > viewport['width'] / 2
        staff.page.get_by_role('button', name='더보기 메뉴').click()
        assert not staff.page.locator('#nav').get_by_role('link', name='내 알림', exact=True).is_visible()
        assert staff.page.locator('#nav').get_by_role('link', name='상담 기록·통계', exact=True).is_visible()
    staff.ctx.close()


@pytest.mark.parametrize('viewport', [PC, MOBILE])
def test_student_has_no_staff_bell_or_inbox_requests(server, browser, viewport):  # noqa: F811
    base, _ = server
    student = Session(browser, base, 'bell-student@example.test', viewport, service_workers='block')
    calls = []
    student.page.on('request', lambda request: calls.append(request.url) if '/api/inbox' in request.url else None)
    student.page.reload()
    student.page.wait_for_selector('body[data-ready="/booking"]')
    assert student.page.locator('.inbox-bell').count() == 0
    assert student.page.locator('#nav a[href="#/inbox"]').count() == 0
    assert calls == []
    student.ctx.close()


@pytest.mark.parametrize('viewport', [PC, MOBILE])
def test_inbox_can_reach_older_unread_notifications(server, browser, viewport):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, 'prof@test.ac.kr', viewport, service_workers='block')
    def inbox(route):
        older = 'before_id=20' in route.request.url
        nid = 10 if older else 20
        route.fulfill(json={'items': [{'id': nid, 'kind': 'created', 'title': f'가상 알림 {nid}',
            'body': '예약 관리에서 확인하세요.', 'url': '#/bookings', 'created_on': '2026-11-13', 'read': False}],
            'unread': 2, 'has_more': not older, 'next_before_id': None if older else 20})
    staff.page.route('**/api/inbox**', inbox)
    staff.go('/inbox')
    staff.page.get_by_role('heading', name='가상 알림 20', exact=True).wait_for()
    staff.page.get_by_role('button', name='이전 알림 더 보기').click()
    staff.page.get_by_role('heading', name='가상 알림 10', exact=True).wait_for()
    assert staff.page.locator('[data-notification-id]').count() == 2
    assert staff.page.get_by_role('button', name='이전 알림 더 보기').is_hidden()
    staff.page.get_by_role('button', name='미읽음만', exact=True).click()
    assert staff.page.get_by_role('button', name='미읽음만', exact=True).get_attribute('aria-pressed') == 'true'
    assert staff.page.locator('body').evaluate('e => e.scrollWidth <= innerWidth')
    staff.ctx.close()


@pytest.mark.parametrize('viewport', [PC, MOBILE])
@pytest.mark.parametrize('email', ['prof@test.ac.kr', 'admin@test.ac.kr'])
def test_content_open_marks_read_and_read_all_survives_reload(server, browser, viewport, email):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, email, viewport, service_workers='block')
    items = [{'id': i, 'kind': 'created', 'title': f'가상 알림 {i}', 'body': '가상 내용',
        'url': '#/bookings', 'created_on': '2026-11-13', 'read': False} for i in range(1, 6)]
    writes = []
    def inbox(route):
        if route.request.method == 'PUT':
            writes.append(route.request.url)
            for item in items:
                if route.request.url.endswith('/read-all') or route.request.url.endswith(f"/{item['id']}/read"):
                    item['read'] = True
            route.fulfill(json={'ok': True, 'unread': sum(not x['read'] for x in items)})
        else:
            selected = [x for x in items if not x['read']] if 'unread_only=true' in route.request.url else items
            route.fulfill(json={'items': selected, 'unread': sum(not x['read'] for x in items), 'has_more': False})
    staff.page.route('**/api/inbox**', inbox)
    staff.page.reload()
    staff.page.get_by_role('button', name='알림 열기, 읽지 않은 알림 5건', exact=True).click()
    panel = staff.page.locator('#inbox-popover')
    panel.locator('.inbox-row-link').first.click()
    staff.page.wait_for_url('**/#/bookings')
    # URL changes before the asynchronous route/header render completes.
    staff.page.wait_for_selector('body[data-ready="/bookings"]', state='attached')
    staff.page.get_by_role('button', name='알림 열기, 읽지 않은 알림 4건', exact=True).wait_for()
    assert items[0]['read'] and len(writes) == 1
    staff.go('/inbox')
    staff.page.locator('[data-notification-id="2"]').click()
    staff.page.wait_for_url('**/#/bookings')
    # URL changes before the asynchronous route/header render completes.
    staff.page.wait_for_selector('body[data-ready="/bookings"]', state='attached')
    staff.page.get_by_role('button', name='알림 열기, 읽지 않은 알림 3건', exact=True).wait_for()
    staff.go('/inbox')
    staff.page.get_by_role('button', name='모두 읽음 처리', exact=True).click()
    staff.page.get_by_text('읽지 않은 알림 0건', exact=True).wait_for()
    assert staff.page.locator('.inbox-badge').is_hidden()
    staff.page.reload()
    staff.page.get_by_role('button', name='알림 열기', exact=True).wait_for()
    assert staff.page.locator('.inbox-badge').is_hidden()
    assert staff.page.locator('body').evaluate('e => e.scrollWidth <= innerWidth')
    assert len(writes) == 3
    staff.ctx.close()


@pytest.mark.parametrize('viewport', [PC, MOBILE])
def test_read_failure_does_not_hide_count_and_focus_refreshes(server, browser, viewport):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, 'prof@test.ac.kr', viewport, service_workers='block')
    item = {'id': 1, 'title': '가상 알림', 'body': '가상 내용', 'url': '#/bookings',
            'created_on': '2026-11-13', 'read': False}
    def inbox(route):
        if route.request.method == 'PUT':
            route.fulfill(status=503, json={'message': '가상 저장 실패'})
        else:
            route.fulfill(json={'items': [item], 'unread': int(not item['read']), 'has_more': False})
    staff.page.route('**/api/inbox**', inbox)
    staff.go('/inbox')
    staff.page.locator('[data-notification-id="1"]').click()
    staff.page.get_by_text('가상 저장 실패', exact=True).wait_for()
    assert staff.page.url.endswith('#/inbox')
    staff.page.get_by_role('button', name='알림 열기, 읽지 않은 알림 1건', exact=True).wait_for()
    item['read'] = True  # Simulate a read from another device.
    staff.page.evaluate('window.dispatchEvent(new Event("focus"))')
    staff.page.get_by_text('읽지 않은 알림 0건', exact=True).wait_for()
    assert staff.page.locator('.inbox-badge').is_hidden()
    staff.ctx.close()


@pytest.mark.parametrize('viewport', [PC, MOBILE])
def test_close_during_read_does_not_navigate_and_storage_refreshes(server, browser, viewport):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, 'prof@test.ac.kr', viewport, service_workers='block')
    item = {'id': 1, 'title': '가상 알림', 'body': '가상 내용', 'url': '#/suggestions',
            'created_on': '2026-11-13', 'read': False}
    pending = []
    def inbox(route):
        if route.request.method == 'PUT':
            pending.append(route)
        else:
            route.fulfill(json={'items': [item], 'unread': int(not item['read']), 'has_more': False})
    staff.page.route('**/api/inbox**', inbox)
    staff.page.reload()
    staff.page.get_by_role('button', name='알림 열기, 읽지 않은 알림 1건', exact=True).click()
    before = staff.page.url
    panel = staff.page.locator('#inbox-popover')
    with staff.page.expect_request('**/api/inbox/1/read'):
        panel.locator('.inbox-row-link').click()
    panel.get_by_role('button', name='닫기', exact=True).click()
    assert len(pending) == 1
    item['read'] = True
    pending[0].fulfill(json={'ok': True, 'unread': 0})
    staff.page.get_by_role('button', name='알림 열기', exact=True).wait_for()
    assert staff.page.url == before
    assert panel.is_hidden()
    item['read'] = False
    staff.page.evaluate('window.dispatchEvent(new StorageEvent("storage", {key: "inbox-refresh"}))')
    staff.page.get_by_role('button', name='알림 열기, 읽지 않은 알림 1건', exact=True).wait_for()
    staff.ctx.close()


@pytest.mark.parametrize('viewport', [PC, MOBILE])
def test_notification_target_exact_cancelled_and_legacy(server, browser, viewport):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, 'prof@test.ac.kr', viewport, service_workers='block')
    page = staff.page
    slot = {'id': 991, 'start_at': '2026-01-05T01:00:00Z', 'end_at': '2026-01-05T01:30:00Z',
            'capacity': 2, 'kind': 'group', 'status': 'cancelled', 'remaining': 0, 'bookable': False}
    booking = {'id': 994, 'slot': slot, 'status': 'cancelled', 'student_name': '정확한 예약자',
               'student_email': 'target@example.test', 'professor_note': '보존된 상담 기록', 'topic': '원래 예약'}
    def target(route):
        nid = route.request.url.split('/api/inbox/')[1].split('/')[0]
        route.fulfill(json={'type': 'booking', 'notification': {'title': '예약 취소', 'body': ''},
                            'booking': booking if nid == '777' else None, 'unavailable': nid != '777'})
    page.route('**/api/inbox/*/target', target)
    page.route('**/api/slots?*', lambda r: r.fulfill(json=[]))
    page.route('**/api/bookings?*', lambda r: r.fulfill(json=[]))
    page.route('**/api/lectures?*', lambda r: r.fulfill(json=[]))
    staff.go('/inbox/777')
    page.get_by_role('dialog', name='예약 취소', exact=True).wait_for()
    assert page.locator('.notification-booking-summary textarea').count() == 0
    page.get_by_role('button', name='기록·예약 관리', exact=True).click()
    page.get_by_role('dialog', name='예약·상담 상세').wait_for()
    assert page.locator('.booking-detail').get_by_text('정확한 예약자', exact=False).count() == 1
    assert page.locator('.booking-detail textarea').input_value() == '보존된 상담 기록'
    assert 'cancelled' not in page.locator('.booking-detail').inner_text()
    assert page.get_by_role('button', name='예약 취소', exact=True).count() == 0
    page.wait_for_timeout(3000)
    assert page.locator('.notification-target').count() == 0
    page.keyboard.press('Escape')
    staff.go('/inbox/778')
    page.get_by_text('이 알림의 예약을 찾을 수 없습니다.', exact=False).wait_for()
    assert page.get_by_role('dialog').count() == 0
    staff.ctx.close()


@pytest.mark.parametrize('viewport', [PC, MOBILE])
def test_escape_after_inbox_refresh_replaces_focused_control(server, browser, viewport):  # noqa: F811
    """A delayed refresh must not strand an open popover after its focused child is replaced."""
    base, _ = server
    staff = Session(browser, base, 'prof@test.ac.kr', viewport, service_workers='block')
    p = staff.page
    try:
        p.route('**/api/inbox**', lambda route: route.fulfill(json={'items': [], 'unread': 0}))
        p.reload()
        p.wait_for_selector('body[data-ready]')
        p.get_by_role('button', name='알림 열기', exact=True).click()
        close = p.get_by_role('region', name='알림 모아보기').get_by_role('button', name='닫기', exact=True)
        # Finish the opening refresh before starting the controlled refresh-under-focus case.
        p.wait_for_load_state('networkidle')
        old_close = close.evaluate_handle('e => { e.focus(); return e; }').as_element()
        assert old_close.evaluate('e => e === document.activeElement')
        p.evaluate('window.dispatchEvent(new Event("inbox-changed"))')
        old_close.wait_for_element_state('hidden')
        assert not old_close.evaluate('e => e.isConnected')
        p.keyboard.press('Escape')
        assert p.locator('#inbox-popover').is_hidden()
        assert p.locator('.inbox-bell').evaluate('e => e === document.activeElement')
    finally:
        staff.close()


@pytest.mark.parametrize('email', ['prof@test.ac.kr', 'admin@test.ac.kr'])
@pytest.mark.parametrize('viewport', [PC, {'width': 384, 'height': 660}])
def test_direct_notification_target_marks_read_and_clears_badge(server, browser, viewport, email):  # noqa: F811
    """Opening a saved detail URL counts as reading, just like clicking a row."""
    base, _ = server
    staff = Session(browser, base, email, viewport, service_workers='block')
    item = {'id': 901, 'kind': 'created', 'title': '직접 연 알림', 'body': '시험 내용',
            'url': '#/inbox/901', 'read': False}
    writes = []

    def inbox(route):
        if route.request.url.endswith('/target'):
            route.fulfill(json={'notification': item, 'type': 'booking',
                                'booking': None, 'unavailable': True})
        elif route.request.method == 'PUT':
            writes.append(route.request.url)
            item['read'] = True
            route.fulfill(json={'ok': True, 'unread': 0})
        else:
            route.fulfill(json={'items': [item], 'unread': int(not item['read']), 'has_more': False})

    staff.page.route('**/api/inbox**', inbox)
    staff.page.reload()
    staff.page.get_by_role('button', name='알림 열기, 읽지 않은 알림 1건', exact=True).wait_for()
    staff.go('/inbox/901')
    staff.page.get_by_role('heading', name='직접 연 알림', exact=True).wait_for()
    assert len(writes) == 1
    staff.page.get_by_role('button', name='알림 열기', exact=True).wait_for()
    assert staff.page.locator('.inbox-badge').is_hidden()
    staff.page.reload()
    staff.page.get_by_role('heading', name='직접 연 알림', exact=True).wait_for()
    assert len(writes) == 1  # Already-read details do not create another write.
    assert staff.page.locator('.inbox-badge').is_hidden()
    staff.close()


def test_direct_target_read_failure_retries_without_hiding_badge(server, browser):  # noqa: F811
    base, _ = server
    staff = Session(browser, base, 'prof@test.ac.kr', MOBILE, service_workers='block')
    item = {'id': 902, 'title': '읽음 저장 시험', 'body': '시험 내용', 'read': False}
    writes = []

    def inbox(route):
        if route.request.url.endswith('/target'):
            route.fulfill(json={'notification': item, 'type': 'booking', 'unavailable': True})
        elif route.request.method == 'PUT':
            writes.append(route.request.url)
            if len(writes) == 1:
                route.fulfill(status=503, json={'message': '읽음 저장 실패'})
            else:
                item['read'] = True
                route.fulfill(json={'ok': True, 'unread': 0})
        else:
            route.fulfill(json={'items': [], 'unread': int(not item['read'])})

    staff.page.route('**/api/inbox**', inbox)
    staff.page.reload()
    staff.page.get_by_role('button', name='알림 열기, 읽지 않은 알림 1건', exact=True).wait_for()
    staff.go('/inbox/902')
    staff.page.get_by_text('읽음 저장 실패', exact=True).wait_for()
    staff.page.get_by_role('button', name='알림 열기, 읽지 않은 알림 1건', exact=True).wait_for()
    staff.page.locator('#view').get_by_role('button', name='다시 시도', exact=True).click()
    staff.page.get_by_role('heading', name='읽음 저장 시험', exact=True).wait_for()
    staff.page.get_by_role('button', name='알림 열기', exact=True).wait_for()
    assert staff.page.locator('.inbox-badge').is_hidden()
    assert len(writes) == 2
    staff.ctx.close()  # Expected 503 logs are intentional.
