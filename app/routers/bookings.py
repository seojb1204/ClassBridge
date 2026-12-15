"""상담 시간·예약 API."""
from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.auth import Principal, require
from app.core.permissions import P
from app.db import get_db
from app.repositories import users as users_repo
from app.schemas.bookings import (
    BookingCancelIn,
    BookingCreateIn,
    BookingRescheduleIn,
    ConsultationNotesPage,
    EventOut,
    MyBookingOut,
    NoteIn,
    NoteSearchIn,
    OutcomeIn,
    SlotCancelIn,
    SlotCreateIn,
    SlotOut,
    SlotReplaceIn,
    SlotUpdateIn,
    StaffBookingFilters,
    StaffBookingOut,
    StaffBookingSearchIn,
    StaffOverviewOut,
    StudentBookingOut,
    StudentChoice,
    StudentChoices,
    StudentSearchIn,
    StudentUpdate,
    StudentUpdateReview,
)
from app.schemas.inputs import DbInt, DbText
from app.services import booking_service as svc
from app.services import staff_insights as insights_svc
from app.services.access_audit import record as record_access
from app.services.booking_revisions import note_revision, slot_revision
from app.services.settings_service import get_settings

router = APIRouter(prefix="/api", tags=["bookings"])


@router.get("/staff/booking-events")
def booking_events(kind: Literal["all", "cancel", "change"] = "all",
                   before_id: int | None = Query(None, ge=1, le=2_147_483_647), limit: int = Query(30, ge=1, le=100),
                   p: Principal = Depends(require(P.BOOKING_MANAGE)), db: Session = Depends(get_db)):
    from app.services.booking_activity import list_activity
    return list_activity(db, kind, before_id, limit)


def _staff_out(b, u) -> StaffBookingOut:
    base = MyBookingOut.model_validate(b).model_dump()
    return StaffBookingOut(**base, student_id=u.id if u else None,
                           student_name=u.name if u else b.applicant_name, student_email=u.email if u else "",
                           professor_note=b.professor_note, note_revision=note_revision(b.professor_note))


def _student(db: Session, b):
    return users_repo.get(db, b.student_id) if b.student_id is not None else None


def _out(p: Principal, db: Session, b):
    if p.can(P.BOOKING_MANAGE):
        return _staff_out(b, _student(db, b))
    return MyBookingOut.model_validate(b)


# ── 공개하는 예약 정책 (로그인 사용자만) ──
@router.get("/booking-policy")
def booking_policy(p: Principal = Depends(require(P.SLOT_VIEW)), db: Session = Depends(get_db)):
    settings = get_settings(db)
    return {**({"default_break_minutes": settings["default_break_minutes"]} if p.can(P.SLOT_MANAGE) else {}),
            "booking_window_days": settings["booking_window_days"],
            "booking_deadline_minutes": settings["booking_deadline_minutes"],
            "booking_deadline_hours": settings["booking_deadline_minutes"] / 60,
            "cancel_deadline_minutes": settings["booking_deadline_minutes"],
            "cancel_deadline_hours": settings["booking_deadline_minutes"] / 60}


# ── 상담 시간 ──
@router.get("/slots/available-days")
def available_days(staff_move_from: DbInt | None = Query(None, gt=0),
                   p: Principal = Depends(require(P.SLOT_VIEW)), db: Session = Depends(get_db)):
    """예약 가능 날짜별 시간 수. 교수자·관리자는 일정 조정 시 원래 시간 ID를 제외할 수 있다."""
    return svc.available_days(db, p.user, staff_move_from=staff_move_from)


@router.get("/slots", response_model=list[SlotOut])
def list_slots(start: date = Query(...), days: int = Query(7, ge=1, le=62),
               p: Principal = Depends(require(P.SLOT_VIEW)), db: Session = Depends(get_db)):
    s, e = svc.kst_range(start, days)
    return [SlotOut(id=v.slot.id, start_at=v.slot.start_at, end_at=v.slot.end_at, kind=v.slot.kind,
                    capacity=v.slot.capacity, remaining=v.remaining, status=v.slot.status,
                    location=v.slot.location, note=v.slot.note, mine=v.mine, bookable=v.bookable,
                    reason=v.reason, can_delete=v.can_delete, revision=slot_revision(v.slot))
            for v in svc.list_slots_for(db, p.user, s, e)]


@router.post("/slots", status_code=201)
def create_slots(body: SlotCreateIn, p: Principal = Depends(require(P.SLOT_MANAGE)),
                 db: Session = Depends(get_db)):
    return svc.create_slots(db, p.user, svc.SlotSpec(**body.model_dump()))


@router.post("/slots/preview")
def preview_slots(body: SlotCreateIn, p: Principal = Depends(require(P.SLOT_MANAGE)),
                  db: Session = Depends(get_db)):
    return svc.preview_slots(db, p.user, svc.SlotSpec(**body.model_dump()))


@router.post("/slots/replace")
def replace_unbooked_slots(body: SlotReplaceIn, p: Principal = Depends(require(P.SLOT_MANAGE)),
                           db: Session = Depends(get_db)):
    return svc.replace_unbooked_slots(db, p.user,
                                     svc.SlotSpec(**body.model_dump(exclude={"expected_overlap_ids"})),
                                     body.expected_overlap_ids)


@router.patch("/slots/{slot_id}")
def update_slot(slot_id: DbInt, body: SlotUpdateIn, p: Principal = Depends(require(P.SLOT_MANAGE)),
                db: Session = Depends(get_db)):
    s = svc.update_slot(db, p.user, slot_id, **body.model_dump(exclude_unset=True))
    return {"id": s.id, "capacity": s.capacity, "kind": s.kind, "booked_count": s.booked_count}


@router.post("/slots/{slot_id}/cancel")
def cancel_slot(slot_id: DbInt, body: SlotCancelIn, p: Principal = Depends(require(P.SLOT_MANAGE)),
                db: Session = Depends(get_db)):
    return svc.cancel_slot(db, p.user, slot_id, body.force, body.reason,
                           expected_revision=body.expected_revision, expected_booking_ids=body.expected_booking_ids)


# ── 예약 (학생 본인) ──
@router.get("/bookings/mine", response_model=list[StudentBookingOut])
def my_bookings(p: Principal = Depends(require(P.BOOKING_SELF)), db: Session = Depends(get_db)):
    return [StudentBookingOut.model_validate(b).model_copy(update=summary) for b, summary in svc.my_bookings(db, p.user)]


@router.post("/bookings", status_code=201)
def create_booking(body: BookingCreateIn, p: Principal = Depends(require(P.SLOT_VIEW)),
                   db: Session = Depends(get_db)):
    # 본인/대리 예약 권한은 서비스에서 판정 (student_id 지정은 교수자·관리자만)
    return _out(p, db, svc.book(db, p.user, body.slot_id, body.student_id, body.topic,
                                expected_slot_revision=body.expected_slot_revision,
                                applicant_name=body.applicant_name, student_number=body.student_number,
                                grade=body.grade, consultation_type=body.consultation_type,
                                consultation_mode=body.consultation_mode,
                                start_at=body.start_at, end_at=body.end_at, location=body.location))


@router.post("/bookings/{booking_id}/cancel")
def cancel_booking(booking_id: DbInt, body: BookingCancelIn, p: Principal = Depends(require(P.SLOT_VIEW)),
                   db: Session = Depends(get_db)):
    return _out(p, db, svc.cancel(db, p.user, booking_id, body.reason, expected_slot_id=body.expected_slot_id))


@router.post("/bookings/{booking_id}/reschedule")
def reschedule_booking(booking_id: DbInt, body: BookingRescheduleIn,
                       p: Principal = Depends(require(P.SLOT_VIEW)), db: Session = Depends(get_db)):
    return _out(p, db, svc.reschedule(db, p.user, booking_id, body.new_slot_id, body.reason,
                                      expected_new_slot_revision=body.expected_new_slot_revision,
                                      expected_slot_id=body.expected_slot_id))


# ── 상담 정보 (교수자·관리자, 읽기 전용) ──
@router.get("/staff/overview", response_model=StaffOverviewOut)
def staff_overview(days: int = Query(90, ge=1, le=365),
                   p: Principal = Depends(require(P.BOOKING_MANAGE)),
                   db: Session = Depends(get_db)):
    return insights_svc.overview(db, days)


@router.get("/staff/notes", response_model=ConsultationNotesPage)
def staff_notes(q: DbText = Query("", max_length=80),
                limit: int = Query(20, ge=1, le=50),
                offset: DbInt = Query(0, ge=0, le=100000),
                p: Principal = Depends(require(P.CONSULT_NOTE)),
                db: Session = Depends(get_db)):
    result = insights_svc.notes(db, q, limit, offset)
    record_access(db, p.id, "consultation.read", "booking",
                  ids=[item["booking_id"] for item in result["items"]], fields=["professor_note"])
    return result


@router.post("/staff/notes/search", response_model=ConsultationNotesPage)
def search_notes(body: NoteSearchIn, p: Principal = Depends(require(P.CONSULT_NOTE)),
                 db: Session = Depends(get_db)):
    """검색어는 주소와 중간 서버의 URL 로그에 남지 않도록 본문으로 받는다."""
    return staff_notes(body.q, body.limit, body.offset, p, db)


# ── 예약 관리 (교수자·관리자) ──
def _staff_page(db: Session, params: StaffBookingFilters, response: Response, actor_id: int, q: str = ""):
    s, e = svc.kst_range(params.start, params.days) if params.start else (None, None)
    if params.from_date:
        lower, _ = svc.kst_range(params.from_date, 1)
        s = max(s, lower) if s else lower
    rows, total = svc.search_bookings(db, s, e, params.status, q=q, limit=params.limit, offset=params.offset)
    response.headers["X-Total-Count"] = str(total)
    result = [_staff_out(b, u) for b, u in rows]
    record_access(db, actor_id, "consultation.read", "booking", ids=[item.id for item in result],
                  fields=["professor_note", "student_email"])
    return result


@router.get("/bookings", response_model=list[StaffBookingOut])
def search_bookings(response: Response, params: StaffBookingFilters = Query(),
                    p: Principal = Depends(require(P.BOOKING_MANAGE)), db: Session = Depends(get_db)):
    return _staff_page(db, params, response, p.id)


@router.post("/bookings/search", response_model=list[StaffBookingOut])
def find_student_bookings(body: StaffBookingSearchIn, response: Response,
                          p: Principal = Depends(require(P.BOOKING_MANAGE)), db: Session = Depends(get_db)):
    """학생 이름·학번·이메일로 검색한다. 전체 일치 건수는 X-Total-Count로 반환한다."""
    return _staff_page(db, body, response, p.id, body.q)


@router.post("/bookings/{booking_id}/outcome", response_model=StaffBookingOut)
def set_outcome(booking_id: DbInt, body: OutcomeIn, p: Principal = Depends(require(P.BOOKING_MANAGE)),
                db: Session = Depends(get_db)):
    b = svc.set_outcome(db, p.user, booking_id, body.outcome, expected_status=body.expected_status,
                        expected_slot_id=body.expected_slot_id)
    return _staff_out(b, _student(db, b))


@router.get("/bookings/{booking_id}/note")
def get_note(booking_id: DbInt, p: Principal = Depends(require(P.CONSULT_NOTE)),
             db: Session = Depends(get_db)):
    note = svc.get_note(db, p.user, booking_id)
    return {"note": note, "note_revision": note_revision(note)}


@router.put("/bookings/{booking_id}/note", response_model=StaffBookingOut)
def set_note(booking_id: DbInt, body: NoteIn, p: Principal = Depends(require(P.CONSULT_NOTE)),
             db: Session = Depends(get_db)):
    b = svc.set_note(db, p.user, booking_id, body.note, expected_note_revision=body.expected_note_revision)
    return _staff_out(b, _student(db, b))


@router.get("/bookings/{booking_id}/history", response_model=list[EventOut])
def history(booking_id: DbInt, p: Principal = Depends(require(P.BOOKING_MANAGE)),
            db: Session = Depends(get_db)):
    return svc.booking_history(db, p.user, booking_id)


@router.get("/students", response_model=list[StudentChoice])
def list_students(q: DbText | None = None, p: Principal = Depends(require(P.BOOKING_MANAGE)),
                  db: Session = Depends(get_db)):
    """대리 예약용 학생 목록 (활성 학생의 이름·이메일만)."""
    return users_repo.student_choices(db, q)


@router.post("/students/search", response_model=StudentChoices)
def find_students(body: StudentSearchIn, p: Principal = Depends(require(P.BOOKING_MANAGE)),
                  db: Session = Depends(get_db)):
    """대리 예약·내보내기에서 사용할 활성 학생 검색. 요청당 최대 20명."""
    rows = users_repo.student_choices(db, body.q, offset=body.offset, limit=21)
    return {"items": rows[:20], "has_more": len(rows) > 20}


@router.delete("/slots/{slot_id}", status_code=204)
def delete_empty_slot(slot_id: DbInt, p: Principal = Depends(require(P.SLOT_MANAGE)),
                      db: Session = Depends(get_db)):
    svc.delete_empty_cancelled_slot(db, p.user, slot_id)


@router.get("/bookings/{booking_id}/updates", response_model=StudentUpdateReview | list[StudentUpdate])
def student_updates(booking_id: DbInt, include_current: bool = False,
                    p: Principal = Depends(require(P.BOOKING_SELF)), db: Session = Depends(get_db)):
    """본인에게 표시할 변경 내역과 선택적으로 같은 시점의 상담 시각·장소·상태를 조회한다."""
    from app.services.student_updates import detail
    return detail(db, p.user.id, booking_id, include_current=include_current)


@router.post("/bookings/{booking_id}/updates/{event_id}/read", status_code=204)
def read_student_update(booking_id: DbInt, event_id: DbInt,
                        p: Principal = Depends(require(P.BOOKING_SELF)), db: Session = Depends(get_db)):
    from app.services.student_updates import mark_read
    mark_read(db, p.user.id, booking_id, event_id)
