"""Repeatable synthetic API benchmark. No deployment settings or live data are read."""
from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
import time
import uuid
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.engine import make_url

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings  # noqa: E402
from app.db import Base, utcnow  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Booking, BookingEvent, Slot  # noqa: E402
from app.timeutil import today_kst  # noqa: E402


def benchmark_url() -> str:
    raw = os.getenv("CLASSBRIDGE_BENCH_URL", "")
    if not raw:
        return "sqlite://"
    url = make_url(raw)
    if (url.drivername != "postgresql+psycopg" or url.host != "127.0.0.1"
            or url.database != "classbridge_bench" or url.query):
        raise ValueError("Use a disposable local PostgreSQL classbridge_bench database with no URL options.")
    return raw


def login(app, email):
    client = TestClient(app)
    client.post("/auth/dev/login", json={"email": email}).raise_for_status()
    me = client.get("/api/me").json()
    client.headers["X-CSRF-Token"] = me["csrf_token"]
    return client, me["id"]


def run(samples):
    app = create_app(Settings(env="test", dev_login_enabled=True, ai_mode="disabled",
                              professor_emails=["staff@example.test"], database_url=benchmark_url()))
    engine = app.state.engine
    # One connection, serial requests. The outer transaction (including the
    # private PostgreSQL schema) is rolled back on disconnect. No background jobs.
    with engine.connect() as conn:
        if engine.dialect.name == "postgresql":
            name = f"cb_bench_{uuid.uuid4().hex}"
            conn.exec_driver_sql(f"CREATE SCHEMA {name}")
            conn.exec_driver_sql(f"SET LOCAL search_path = {name}")
        else:
            conn.exec_driver_sql("BEGIN")
        Base.metadata.create_all(conn)
        app.state.SessionLocal.configure(bind=conn, join_transaction_mode="create_savepoint")
        staff, staff_id = login(app, "staff@example.test")
        student, student_id = login(app, "student@example.test")
        now = utcnow()
        monday = today_kst(now) + timedelta(days=7 - today_kst(now).weekday())
        spec = dict(start_date=monday.isoformat(), start_time="09:00", end_time="15:00",
                    duration_minutes=30, break_minutes=0, repeat_weeks=25)
        with app.state.SessionLocal.begin() as db:
            for i in range(100):
                start = now - timedelta(days=i + 1)
                slot = Slot(start_at=start, end_at=start + timedelta(minutes=30),
                            booked_count=1, created_by_id=staff_id)
                db.add(slot)
                db.flush()
                booking = Booking(slot_id=slot.id, student_id=student_id, created_by_id=staff_id, status="completed")
                db.add(booking)
                db.flush()
                db.add(BookingEvent(booking_id=booking.id, actor_id=staff_id, action="book_by_staff"))

        statements = 0

        @event.listens_for(conn, "before_cursor_execute")
        def count_queries(_conn, _cursor, statement, *_args):
            nonlocal statements
            if statement.lstrip().upper().startswith("SELECT"):
                statements += 1

        def measure(label, call, length, expected):
            nonlocal statements
            elapsed, counts = [], []
            for i in range(samples + 3):
                statements = 0
                start = time.perf_counter()
                response = call()
                ms = (time.perf_counter() - start) * 1000
                response.raise_for_status()
                assert length(response.json()) == expected, label
                if i >= 3:
                    elapsed.append(ms)
                    counts.append(statements)
            print(json.dumps({"case": label, "db": engine.dialect.name, "samples": samples,
                              "p50_ms": round(statistics.median(elapsed), 2),
                              "p95_ms": round(sorted(elapsed)[math.ceil(samples * .95) - 1], 2),
                              "select_range": [min(counts), max(counts)]}))

        measure("mine_100", lambda: student.get("/api/bookings/mine"), len, 100)
        measure("preview_300", lambda: staff.post("/api/slots/preview", json=spec), lambda r: r["created"], 300)
        measure("staff_100", lambda: staff.get("/api/bookings"), len, 100)
        measure("staff_page_50", lambda: staff.get("/api/bookings?limit=50"), len, 50)

        def lectures():
            savepoint = conn.begin_nested()
            try:
                return staff.post("/api/lectures", json={
                    "title": "강의 반복 성능 확인", "date": str(monday),
                    "start_time": "15:00", "end_time": "16:00", "weeks": 26})
            finally:
                # Every sample measures the same 26 conflict-free weeks.
                savepoint.rollback()

        measure("lectures_26", lectures, len, 26)
        student.close()
        staff.close()
    engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=30)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("Use at least one sample.")
    run(args.samples)
