"""Measure simultaneous synthetic service calls in a disposable local PostgreSQL schema."""
from __future__ import annotations

import argparse
import json
import math
import statistics
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

from benchmark_quality import benchmark_url
from sqlalchemy import event, func, select

from app.core.errors import Conflict
from app.db import Base, make_engine, make_sessionmaker, utcnow
from app.models import Booking, Slot, User
from app.services.booking_service import book
from app.timeutil import KST, today_kst


def run(rounds: int, workers: int):
    url = benchmark_url()
    if not url.startswith("postgresql+psycopg://"):
        raise ValueError("Set CLASSBRIDGE_BENCH_URL to a disposable local classbridge_bench database.")
    engine = make_engine(url)
    name = f"cb_parallel_{uuid.uuid4().hex}"
    with engine.begin() as setup:
        if setup.exec_driver_sql("SELECT current_database()").scalar_one() != "classbridge_bench":
            raise ValueError("Wrong database for local benchmark")
        setup.exec_driver_sql(f"CREATE SCHEMA {name}")

    def use_private_schema(conn):
        conn.exec_driver_sql(f"SET LOCAL search_path = {name}")

    event.listen(engine, "begin", use_private_schema)
    try:
        Base.metadata.create_all(engine)
        sessions = make_sessionmaker(engine)
        today = today_kst(utcnow())
        monday = today + timedelta(days=7 - today.weekday())
        first = datetime.combine(monday, datetime.min.time(), tzinfo=KST) + timedelta(hours=6)
        sequence = 0
        with sessions.begin() as db:
            teacher = User(google_sub="staff", email="staff@example.test", name="테스트 교수자", role="professor")
            db.add(teacher)
        cases = ("independent", "group", "last_seat")
        expected = 0
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for case in cases:
                elapsed, batches = [], []
                for sample in range(rounds + 2):
                    nslots = workers if case == "independent" else 1
                    capacity = workers if case == "group" else 1
                    with sessions.begin() as db:
                        people = []
                        for i in range(workers):
                            label = f"{case}-{sample}-{i}"
                            person = User(google_sub=label, name=label, email=f"{label}@example.test", role="student")
                            db.add(person)
                            people.append(person)
                        slots = []
                        for _ in range(nslots):
                            day, interval = divmod(sequence, 48)
                            start = first + timedelta(days=day + day // 5 * 2, minutes=interval * 20)
                            slot = Slot(start_at=start, end_at=start + timedelta(minutes=20),
                                        kind="group" if capacity > 1 else "individual",
                                        capacity=capacity, created_by_id=teacher.id)
                            db.add(slot)
                            slots.append(slot)
                            sequence += 1

                    barrier = threading.Barrier(workers)

                    def worker(pair, barrier=barrier):
                        uid, sid = pair
                        with sessions() as db:
                            actor = db.get(User, uid)
                            barrier.wait(15)
                            started = time.perf_counter()
                            outcome = "ok"
                            try:
                                book(db, actor, sid)
                            except Conflict as exc:
                                if exc.code != "slot_full":
                                    raise
                                outcome = exc.code
                            return started, time.perf_counter(), outcome

                    results = list(pool.map(worker, [(p.id, slots[i % nslots].id) for i, p in enumerate(people)]))
                    successes = sum(outcome == "ok" for _, _, outcome in results)
                    assert successes == (1 if case == "last_seat" else workers), results
                    expected += successes
                    if sample >= 2:
                        elapsed.extend((end - start) * 1000 for start, end, _ in results)
                        batches.append((max(r[1] for r in results) - min(r[0] for r in results)) * 1000)
                print(json.dumps({"case": case, "workers": workers, "rounds": rounds,
                                  "p50_ms": round(statistics.median(elapsed), 2),
                                  "p95_ms": round(sorted(elapsed)[math.ceil(len(elapsed) * .95) - 1], 2),
                                  "batch_p50_ms": round(statistics.median(batches), 2)}))
        with sessions() as db:
            assert db.scalar(select(func.count()).select_from(Booking)) == expected
            assert db.scalar(select(func.sum(Slot.booked_count))) == expected
    finally:
        event.remove(engine, "begin", use_private_schema)
        # Only the randomly named schema that this process created above.
        with engine.begin() as cleanup:
            cleanup.exec_driver_sql(f"DROP SCHEMA {name} CASCADE")
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=20, choices=range(1, 31))
    parser.add_argument("--workers", type=int, default=8, choices=range(2, 13))
    args = parser.parse_args()
    run(args.rounds, args.workers)
