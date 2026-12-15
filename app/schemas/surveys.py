from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field, StrictInt

from app.schemas.inputs import InputModel

QType = Literal["short", "long", "single", "multi", "dropdown", "scale5"]


class QuestionIn(InputModel):
    qtype: QType
    title: str = Field(max_length=500)
    required: bool = False
    options: list[str] = Field(default_factory=list, max_length=20)


class QuestionOut(QuestionIn):
    id: int
    position: int

    model_config = {"from_attributes": True}


class SurveyCreateIn(InputModel):
    access_mode: Literal["login", "anonymous"] = "login"
    title: str = Field(max_length=200)
    description: str = Field(default="", max_length=5000)
    course_name: str = Field(default="", max_length=120)
    semester: str = Field(default="", max_length=40)
    questions: list[QuestionIn] = Field(default_factory=list, max_length=50)
    opens_at: AwareDatetime | None = None
    closes_at: AwareDatetime | None = None
    min_results: StrictInt | None = Field(default=None, ge=1, le=50)


class SurveyRevisionIn(InputModel):
    expected_revision: str | None = Field(None, pattern=r"^[a-f0-9]{64}$")


class SurveyTrashIn(SurveyRevisionIn):
    expected_updated_at: AwareDatetime | None = None
    response_count: StrictInt | None = Field(None, ge=0)


class SurveyPurgeIn(SurveyTrashIn):
    confirmation: str
    response_count: StrictInt = Field(ge=0)


class SurveyUpdateIn(SurveyRevisionIn):
    access_mode: Literal["login", "anonymous"] | None = None
    title: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    course_name: str | None = Field(default=None, max_length=120)
    semester: str | None = Field(default=None, max_length=40)
    questions: list[QuestionIn] | None = Field(default=None, max_length=50)
    opens_at: AwareDatetime | None = None
    closes_at: AwareDatetime | None = None
    min_results: StrictInt | None = Field(default=None, ge=1, le=50)


class SurveyOut(BaseModel):
    access_mode: str
    public_token: str | None
    id: int
    title: str
    description: str
    course_name: str
    semester: str
    status: str
    opens_at: datetime | None
    closes_at: datetime | None
    min_results: int
    source_survey_id: int | None
    questions: list[QuestionOut]

    model_config = {"from_attributes": True}


class SurveyEditorOut(SurveyOut):
    revision: str


class SurveyStaffListOut(BaseModel):
    updated_at: datetime
    access_mode: str
    public_token: str | None
    id: int
    title: str
    course_name: str
    semester: str
    status: str
    opens_at: datetime | None
    closes_at: datetime | None
    response_count: int
    min_results: int


class SurveyStudentListOut(BaseModel):
    access_mode: Literal["login", "anonymous"] = "login"
    public_token: str | None = None
    id: int
    title: str
    description: str
    course_name: str
    semester: str
    status: str
    opens_at: datetime | None
    closes_at: datetime | None
    is_open: bool
    participated: bool


class SurveyStudentOut(SurveyOut):
    participated: bool
    is_open: bool


class SubmitIn(InputModel):
    # key = 문항 id(문자열), value = 응답
    answers: dict[str, str | StrictInt | list[str] | None] = Field(max_length=50)
