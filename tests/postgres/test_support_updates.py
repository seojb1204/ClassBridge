"""Concurrent views of a developer thread share a ticket revision."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from tests.conftest import ADMIN, PG_URL, login
from tests.integration.test_support import create
from tests.postgres.test_pg import pg_app  # noqa: F401

pytestmark = pytest.mark.skipif(not PG_URL, reason="TEST_PG_URL 미설정")


def test_concurrent_support_updates_choose_one_writer_then_allow_review(pg_app):  # noqa: F811
    student, dev = login(pg_app, "test@example.test"), login(pg_app, ADMIN)
    url = create(student)
    seen = student.get(url).json()["updated_at"]
    barrier = Barrier(2)

    def send(inbox):
        client = dev if inbox else student
        barrier.wait(timeout=5)
        return client.post(url + "/messages", params={"inbox": inbox},
                           json={"content": "신규 내용", "expected_updated_at": seen})

    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(send, [True, False]))
    assert sorted(r.status_code for r in responses) == [201, 409]
    assert next(r.json()["error"] for r in responses if r.status_code == 409) == "stale_ticket"
    current = student.get(url).json()
    assert len(current["messages"]) == 2
    assert student.post(url + "/messages", json={
        "content": "다시 확인했습니다", "expected_updated_at": current["updated_at"],
    }).status_code == 201
    assert len(dev.get(url + "?inbox=true").json()["messages"]) == 3
