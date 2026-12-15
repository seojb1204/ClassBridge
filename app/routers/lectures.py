"""Staff calendar only. Does not change consultation availability or send notifications."""

from datetime import date, datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from pydantic import Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import Principal, require, require_login
from app.core.errors import BadRequest, Conflict, NotFound
from app.core.permissions import P
from app.db import get_db
from app.models.lecture import Lecture
from app.repositories import audit
from app.schemas.bookings import Revision
from app.schemas.inputs import DbInt, InputModel
from app.services.booking_revisions import lecture_revision
from app.services.booking_service import kst_range
from app.services.calendar_policy import exclude_dates
from app.services.lecture_policy import ensure_lectures_allowed, lock_lecture_write

router = APIRouter(prefix="/api/lectures", tags=["lectures"])
KST = ZoneInfo("Asia/Seoul")


class LectureInput(InputModel):
    expected_revision: Revision | None = None
    title: str = Field(min_length=1, max_length=120)
    location: str = Field(default="", max_length=200)
    date: date
    start_time: time
    end_time: time
    weeks: int = Field(default=1, ge=1, le=26)
    excluded_dates: list[date] = Field(default_factory=list, max_length=26)

    @field_validator("title", "location")
    @classmethod
    def trim(cls, value, info):
        value = value.strip()
        if info.field_name == "title" and not value:
            raise ValueError("강의명을 입력하세요")
        return value

    @model_validator(mode="after")
    def valid_times(self):
        if self.start_time.tzinfo or self.end_time.tzinfo or self.end_time <= self.start_time:
            raise ValueError("한국 시간으로 같은 날의 시작·종료 시간을 입력하세요")
        if self.start_time.second or self.end_time.second or self.start_time.microsecond or self.end_time.microsecond:
            raise ValueError("분 단위로 입력하세요")
        if not 2000 <= self.date.year <= 2100:
            raise ValueError("날짜를 확인하세요")
        return self


class LectureCancelIn(InputModel):
    expected_revisions: list[Revision] | None = Field(None, min_length=1, max_length=26)


def output(row):
    return {
        **{k: getattr(row, k) for k in ("id", "title", "location", "start_at", "end_at", "status", "series_id")},
        "event_type": "lecture",
        "revision": lecture_revision(row),
        "bookable": False,
    }


@router.get("")
def listing(
    start: date,
    days: int = Query(7, ge=1, le=90),
    p: Principal = Depends(require(P.SLOT_MANAGE)),
    db: Session = Depends(get_db),
):
    a, end = kst_range(start, days)
    rows = db.scalars(
        select(Lecture)
        .where(Lecture.start_at < end, Lecture.end_at > a, Lecture.status == "active")
        .order_by(Lecture.start_at, Lecture.id)
    )
    return [output(r) for r in rows]


@router.get("/calendar")
def student_calendar(
    start: date,
    days: int = Query(7, ge=1, le=90),
    p: Principal = Depends(require_login),
    db: Session = Depends(get_db),
):
    """Authenticated read-only timetable; no series or author metadata."""
    a, end = kst_range(start, days)
    rows = db.scalars(select(Lecture).where(
        Lecture.start_at < end, Lecture.end_at > a,
        Lecture.status == "active").order_by(Lecture.start_at, Lecture.id))
    return [{**{k: getattr(row, k) for k in ("id", "title", "location", "start_at", "end_at")},
             "event_type": "lecture", "bookable": False} for row in rows]


@router.post("", status_code=201)
def create(body: LectureInput, p: Principal = Depends(require(P.SLOT_MANAGE)), db: Session = Depends(get_db)):
    days = exclude_dates([body.date + timedelta(weeks=i) for i in range(body.weeks)], body.excluded_dates)
    blocks = [(datetime.combine(day, body.start_time, KST), datetime.combine(day, body.end_time, KST))
              for day in days]
    lock_lecture_write(db, p.id)
    ensure_lectures_allowed(db, blocks)
    series = str(uuid4())
    rows = []
    for start, end in blocks:
        row = Lecture(
            title=body.title,
            location=body.location,
            start_at=start,
            end_at=end,
            series_id=series,
            created_by_id=p.id,
        )
        db.add(row)
        rows.append(row)
    audit.add(db, p.id, "lecture.create", "lecture_series", series, {
        "count": len(rows), "excluded_dates": sorted({str(day) for day in body.excluded_dates})})
    db.commit()
    return [output(row) for row in rows]


@router.patch("/{identifier}")
def update(
    identifier: DbInt, body: LectureInput, p: Principal = Depends(require(P.SLOT_MANAGE)), db: Session = Depends(get_db)
):
    lock_lecture_write(db, p.id)
    row = db.get(Lecture, identifier)
    if not row or row.status != "active":
        raise NotFound("강의를 찾을 수 없습니다")
    if body.weeks != 1 or body.excluded_dates:
        raise BadRequest("이번 강의만 수정할 수 있습니다")
    if body.expected_revision is not None and lecture_revision(row) != body.expected_revision:
        raise Conflict("다른 화면에서 강의가 변경되었습니다. 최신 강의를 확인하세요.", code="lecture_changed")
    start, end = datetime.combine(body.date, body.start_time, KST), datetime.combine(body.date, body.end_time, KST)
    ensure_lectures_allowed(db, [(start, end)], identifier)
    row.title, row.location = body.title, body.location
    row.start_at, row.end_at = start, end
    audit.add(db, p.id, "lecture.update", "lecture", identifier)
    db.commit()
    return output(row)


def _series(db: Session, row: Lecture) -> list[Lecture]:
    stmt = (select(Lecture).where(Lecture.series_id == row.series_id, Lecture.status == "active")
            .order_by(Lecture.start_at, Lecture.id))
    return list(db.scalars(stmt))


@router.get("/{identifier}/series")
def series_preview(identifier: DbInt, p: Principal = Depends(require(P.SLOT_MANAGE)), db: Session = Depends(get_db)):
    row = db.get(Lecture, identifier)
    if not row or row.status != "active":
        raise NotFound("강의를 찾을 수 없습니다")
    return [output(item) for item in _series(db, row)]


@router.post("/{identifier}/cancel")
def cancel(
    identifier: DbInt, series: bool = False, body: LectureCancelIn | None = None,
    p: Principal = Depends(require(P.SLOT_MANAGE)), db: Session = Depends(get_db)
):
    lock_lecture_write(db, p.id)
    row = db.get(Lecture, identifier)
    if not row:
        raise NotFound("강의를 찾을 수 없습니다")
    if row.status != "active":
        if (body and body.expected_revisions) or series:
            raise Conflict("이미 삭제한 강의입니다. 시간표를 다시 확인하세요.", code="lecture_changed")
        return {"cancelled": 0}
    rows = _series(db, row) if series else [row]
    if body and body.expected_revisions is not None and (
            body.expected_revisions != [lecture_revision(item) for item in rows]):
        raise Conflict("강의 일정이 바뀌어 삭제하지 않았습니다. 범위를 다시 확인하세요.", code="lecture_changed")
    for item in rows:
        item.status = "cancelled"
    audit.add(db, p.id, "lecture.cancel", "lecture", identifier, {"series": series, "count": len(rows)})
    db.commit()
    return {"cancelled": len(rows)}
