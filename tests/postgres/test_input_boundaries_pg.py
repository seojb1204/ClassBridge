"""PostgreSQL integration for UTF-8 and date/ID validation."""
import pytest

from tests.conftest import PG_URL, PROF, login
from tests.integration.test_input_boundaries import assert_portable_errors
from tests.postgres.test_pg import pg_app  # noqa: F401

pytestmark = pytest.mark.skipif(not PG_URL, reason="TEST_PG_URL 미설정")


def test_portable_input_limits(pg_app):  # noqa: F811
    assert_portable_errors(pg_app, login(pg_app, PROF))
