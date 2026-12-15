from datetime import date, timedelta

import pytest

from app.services.booking_policy import expand_days
from scripts.seed_demo import demo_schedule
from tests.conftest import local_server_env, validate_pg_test_url


def test_browser_fixtures_use_only_their_own_database_and_local_workers(monkeypatch, tmp_path):
    for name in ("DATABASE_URL_DIRECT", "DATABASE_URL", "GMAIL_REFRESH_TOKEN", "PUSH_PRIVATE_KEY",
                 "GOOGLE_CLIENT_ID", "AI_API_KEY", "STAGING_MODE", "TEST_PG_URL", "SECRET_KEY"):
        monkeypatch.setenv(name, "inherited")
    env = local_server_env(tmp_path / "test.db", "http://127.0.0.1:12345")
    assert "inherited" not in env.values()
    assert env["DATABASE_URL"] == f"sqlite:///{tmp_path / 'test.db'}"
    assert env["GMAIL_NOTIFICATIONS_ENABLED"] == env["PUSH_ENABLED"] == "false"
    assert env["AI_MODE"] == "demo"


def test_postgres_suite_rejects_an_unintended_target_before_connecting():
    validate_pg_test_url("postgresql+psycopg://qa@127.0.0.1:5544/classbridge_test")
    for wrong in ("sqlite:///classbridge_test", "postgresql://localhost/postgres",
                  "postgresql://db.example.test/classbridge_test",
                  "postgresql://localhost/classbridge_test?host=other",
                  "postgresql://localhost/classbridge_test?dbname=other"):
        with pytest.raises(ValueError):
            validate_pg_test_url(wrong)


@pytest.mark.parametrize("weekday", range(7))
def test_demo_always_offers_four_distinct_upcoming_weekdays(weekday):
    today = date(2026, 12, 14) + timedelta(days=weekday)
    start, weekdays = demo_schedule(today)
    days = expand_days(start, weekdays, 2)
    assert start == days[0] and start > today
    assert len(set(days)) == 4 and all(day.weekday() < 5 for day in days)
