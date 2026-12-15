"""Run only inside the dedicated local PostgreSQL fixture."""
import pytest
from alembic import command

from tests.conftest import PG_URL
from tests.integration.test_long_move_history import check_move_history
from tests.postgres.test_pg import _alembic, pg_app  # noqa: F401

pytestmark = pytest.mark.skipif(not PG_URL, reason="TEST_PG_URL 미설정")


def test_pg_move_history_upgrade(pg_app):  # noqa: F811
    cfg = _alembic(PG_URL)
    command.downgrade(cfg, "0016")
    check_move_history(pg_app, cfg)
