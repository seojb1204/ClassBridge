"""Downloads keep optional fields opt-in from SQL through the actual file."""
from io import BytesIO

from openpyxl import load_workbook
from sqlalchemy import event

from app.models import Booking
from tests.conftest import future_day, make_slots


def test_download_projection_and_readable_workbook(app, clients):
    prof = clients["prof"]
    day = future_day()
    slot = make_slots(prof, day=day)[0]
    booking = clients["s1"].post("/api/bookings", json={
        "slot_id": slot, "topic": "관심 분야\n두 번째 줄", "applicant_name": "가상 학생", "student_number": "001234",
    }).json()
    prof.put(f"/api/bookings/{booking['id']}/note", json={"note": "별도의 상담 메모"})
    queries = []
    url = f"/api/exports/consultations?start={day}&end={day}"

    @event.listens_for(app.state.engine, "before_cursor_execute")
    def count(conn, cursor, stmt, *args):
        if "bookings" in stmt:
            queries.append(stmt.lower())

    try:
        result = prof.get(url)
    finally:
        event.remove(app.state.engine, "before_cursor_execute", count)
    assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store"
    assert len(queries) == 1
    assert all(col not in queries[0] for col in (
        "professor_note", "student_number", "users.email", "users.google_sub", "bookings.grade", "booking_events",
    ))
    assert queries[0].count("join slots") == 1
    data = load_workbook(BytesIO(result.content))
    ws = data["상담 목록"]
    assert ws.freeze_panes == "A2" and ws.auto_filter.ref == "A1:H2"
    assert ws["A1"].font.bold and ws["H2"].alignment.wrap_text
    assert ws.column_dimensions["A"].width >= 19 and ws.column_dimensions["H"].width >= 30
    assert ws["H2"].value == "관심 분야\n두 번째 줄"
    assert data["상태별 통계"]["B2"].value == 1
    opt = prof.get(url + "&include_contacts=true&include_numbers=true&include_notes=true")
    ws = load_workbook(BytesIO(opt.content))["상담 목록"]
    assert ws["I2"].value == "001234" and ws["K2"].value == "s1@test.ac.kr"
    assert ws["L2"].value == "별도의 상담 메모" and ws.auto_filter.ref == "A1:L2"


def test_legacy_control_characters_do_not_break_the_whole_export(app, clients):
    prof = clients["prof"]
    day = future_day()
    slot = make_slots(prof, day=day)[0]
    booking = clients["s1"].post("/api/bookings", json={"slot_id": slot}).json()
    with app.state.SessionLocal.begin() as db:
        item = db.get(Booking, booking["id"])
        item.topic = "인용문\u000b다음 줄\uffff"
        item.applicant_name = "\ufeff=표시용"
    url = f"/api/exports/consultations?start={day}&end={day}"
    result = prof.get(url)
    assert result.status_code == 200
    ws = load_workbook(BytesIO(result.content))["상담 목록"]
    assert ws["C2"].data_type == "s" and ws["C2"].value.startswith("'")
    assert "인용문" in ws["H2"].value and "다음 줄" in ws["H2"].value
    csv = prof.get(url + "&format=csv").content.decode("utf-8-sig")
    assert "'\ufeff=표시용" in csv and "\u000b" not in csv
    html = prof.get(url + "&format=print")
    assert html.headers["Referrer-Policy"] == "no-referrer" and "\u000b" not in html.text
