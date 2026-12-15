from __future__ import annotations

from datetime import date, datetime, time
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.inputs import InputModel

Revision = Annotated[str, Field(pattern="^[0-9a-f]{64}$")]


class SlotOut(BaseModel):
    id: int
    revision: Revision
    start_at: datetime
    end_at: datetime
    kind: str
    capacity: int
    remaining: int
    status: str
    location: str
    note: str
    mine: bool
    bookable: bool
    reason: str
    can_delete: bool = False


class SlotCreateIn(InputModel):
    expected_plan_revision: Revision | None = None
    start_date: date
    start_time: time
    end_time: time
    duration_minutes: int = Field(ge=5, le=240)
    kind: Literal["individual", "group"] = "individual"
    capacity: int = Field(default=1, ge=1, le=100)
    break_minutes: int | None = Field(default=None, ge=0, le=120)
    repeat_weeks: int = Field(default=1, ge=1, le=26)
    weekdays: list[int] | None = None
    excluded_dates: list[date] = Field(default_factory=list, max_length=130)
    location: str = Field(default="", max_length=200)
    note: str = Field(default="", max_length=500)


class SlotReplaceIn(SlotCreateIn):
    expected_overlap_ids: list[int] = Field(default_factory=list, max_length=300)


class SlotUpdateIn(InputModel):
    expected_revision: Revision | None = None
    capacity: int | None = Field(default=None, ge=1, le=100)
    kind: Literal["individual", "group"] | None = None
    location: str | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=500)
    start_at: datetime | None = None
    end_at: datetime | None = None


class SlotCancelIn(InputModel):
    expected_revision: Revision | None = None
    expected_booking_ids: list[int] | None = Field(default=None, max_length=100)
    force: bool = False
    reason: str = Field(default="", max_length=500)


class BookingCreateIn(InputModel):
    slot_id: int | None = None
    expected_slot_revision: Revision | None = None
    start_at: datetime | None = None
    end_at: datetime | None = None
    location: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def booking_time_source(self):
        if self.slot_id is not None:
            if self.start_at is not None or self.end_at is not None:
                raise ValueError("상담 시간 선택과 날짜 직접 입력 중 하나만 사용하세요")
        elif self.start_at is None or self.end_at is None:
            raise ValueError("상담 시간 또는 시작·종료 시각이 필요합니다")
        return self

    student_id: int | None = None  # 교수자·관리자만 사용 가능 (서버에서 검증)
    topic: str = Field(default="", max_length=500)
    # The student enters these values; do not treat them as verified credentials.
    applicant_name: str = Field(default="", max_length=100)
    student_number: str = Field(default="", max_length=30)
    grade: int | None = Field(default=None, ge=1, le=4)
    consultation_type: Literal["career", "employment", "academics", "campus", "other"] = "other"
    consultation_mode: Literal["in_person", "online"] = "in_person"


class StudentSearchIn(InputModel):
    q: str = Field("", max_length=320)
    offset: int = Field(0, ge=0, le=2_147_483_647)


class StudentChoice(BaseModel):
    id: int
    name: str
    email: str


class StudentChoices(BaseModel):
    items: list[StudentChoice]
    has_more: bool


class StaffBookingFilters(InputModel):
    start: date | None = None
    days: int = Field(31, ge=1, le=370)
    status: str | None = Field(None, max_length=40)
    from_date: date | None = None
    limit: int | None = Field(None, ge=1, le=100)
    offset: int = Field(0, ge=0, le=1_000_000)


class StaffBookingSearchIn(StaffBookingFilters):
    q: str = Field(min_length=1, max_length=100)
    limit: int = Field(50, ge=1, le=100)


class BookingCancelIn(InputModel):
    expected_slot_id: int | None = None
    reason: str = Field(default="", max_length=500)


class BookingRescheduleIn(InputModel):
    new_slot_id: int
    expected_new_slot_revision: Revision | None = None
    expected_slot_id: int | None = None
    reason: str = Field(default="", max_length=500)


class OutcomeIn(InputModel):
    outcome: Literal["completed", "no_show"]
    expected_slot_id: int | None = None
    expected_status: str | None = Field(default=None, max_length=20)


class NoteIn(InputModel):
    note: str = Field(max_length=10000)
    expected_note_revision: Revision | None = None


class SlotBrief(BaseModel):
    id: int
    start_at: datetime
    end_at: datetime
    kind: str
    location: str
    note: str = ""

    model_config = {"from_attributes": True}


class MyBookingOut(BaseModel):
    """학생 본인용: 상담 기록(professor_note)은 포함하지 않는다."""
    id: int
    status: str
    topic: str
    applicant_name: str
    student_number: str
    grade: int | None
    consultation_type: str
    consultation_mode: str
    cancel_reason: str
    created_at: datetime
    slot: SlotBrief
    latest_update_id: int = 0
    unread_update: bool = False

    model_config = {"from_attributes": True}


class StudentBookingOut(MyBookingOut):
    change_deadline: datetime | None = None
    can_change: bool = False


class StaffBookingOut(MyBookingOut):
    student_id: int | None
    student_name: str
    student_email: str
    professor_note: str
    note_revision: Revision


class StaffOverviewOut(BaseModel):
    period_start: date
    period_end: date
    days: int
    upcoming_days: int = 14
    total_bookings: int
    status_counts: dict[str, int]
    recorded_notes: int
    open_slots: int
    upcoming_14_days: int
    completion_rate: float | None
    type_counts: dict[str, int]
    mode_counts: dict[str, int]


class ConsultationNoteOut(BaseModel):
    booking_id: int
    note_revision: Revision
    start_at: datetime
    student_name: str
    student_number: str
    consultation_type: str
    consultation_mode: str
    status: str
    note: str


class NoteSearchIn(InputModel):
    q: str = Field("", max_length=80)
    limit: int = Field(20, ge=1, le=50)
    offset: int = Field(0, ge=0, le=100000)


class ConsultationNotesPage(BaseModel):
    total: int
    items: list[ConsultationNoteOut]


class EventOut(BaseModel):
    id: int
    actor_id: int
    action: str
    detail: str
    at: datetime

    model_config = {"from_attributes": True}


class StudentUpdate(BaseModel):
    id: int
    action: str
    detail: str
    at: datetime


class StudentUpdateReview(BaseModel):
    status: str
    start_at: datetime
    end_at: datetime
    location: str
    events: list[StudentUpdate]
