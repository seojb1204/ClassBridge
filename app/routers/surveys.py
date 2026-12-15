"""설문 API. 익명 제출 경로는 접근 로그에서 제외된다 (core/middleware.py)."""
from __future__ import annotations

from datetime import datetime, timezone

import qrcode
from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response as HttpResponse
from qrcode.image.svg import SvgPathFillImage
from sqlalchemy.orm import Session

from app.core.auth import Principal, require
from app.core.features import require_surveys as feature_on
from app.core.permissions import P
from app.db import get_db
from app.infra.excel import build_workbook
from app.infra.qr import png_qr
from app.repositories import surveys as repo
from app.schemas.inputs import DbInt
from app.schemas.surveys import (
    SubmitIn,
    SurveyCreateIn,
    SurveyEditorOut,
    SurveyOut,
    SurveyPurgeIn,
    SurveyRevisionIn,
    SurveyStaffListOut,
    SurveyStudentListOut,
    SurveyStudentOut,
    SurveyTrashIn,
    SurveyUpdateIn,
)
from app.services import feedback_management as management
from app.services import survey_service as svc
from app.services.access_audit import record as record_access
from app.services.settings_service import get_settings
from app.services.survey_service import QuestionInput

router = APIRouter(prefix="/api/surveys", tags=["surveys"])


@router.get("/{survey_id}/qr.png", dependencies=[Depends(feature_on)])
def survey_qr_png(survey_id: DbInt, request: Request, p: Principal = Depends(require(P.SURVEY_MANAGE)),
                  db: Session = Depends(get_db)):
    survey, url = _survey_share_url(db, survey_id, request)
    return HttpResponse(png_qr(url), media_type="image/png",
                        headers={"Content-Disposition": f'inline; filename="survey-{survey.id}-qr.png"'})


def _survey_share_url(db, survey_id, request):
    survey = svc.get(db, survey_id)
    if survey.status != "published":
        from app.core.errors import Conflict
        raise Conflict("게시된 설문만 QR로 공유할 수 있습니다")
    target = f"public/{survey.public_token}" if survey.access_mode == "anonymous" else f"take/{survey.id}"
    return survey, f"{request.app.state.settings.base_url}/#/surveys/{target}"


@router.get("/{survey_id}/qr.svg", dependencies=[Depends(feature_on)])
def survey_qr(survey_id: DbInt, request: Request, p: Principal = Depends(require(P.SURVEY_MANAGE)),
              db: Session = Depends(get_db)):
    survey, url = _survey_share_url(db, survey_id, request)
    image = qrcode.make(url, image_factory=SvgPathFillImage, border=4)
    return HttpResponse(image.to_string(), media_type="image/svg+xml",
                        headers={"Content-Disposition": f'inline; filename="survey-{survey.id}-qr.svg"'})


def _q(items) -> list[QuestionInput]:
    return [QuestionInput(q.qtype, q.title, q.required, q.options) for q in items]


# ── 교수자·관리자 ──
@router.get("", response_model=list[SurveyStaffListOut], dependencies=[Depends(feature_on)])
def staff_list(trash: bool = False, p: Principal = Depends(require(P.SURVEY_MANAGE)),
                     db: Session = Depends(get_db)):
    counts = repo.response_counts(db)
    return [SurveyStaffListOut(id=s.id, title=s.title, access_mode=s.access_mode, public_token=s.public_token,
                               course_name=s.course_name, updated_at=s.updated_at,
                               semester=s.semester, status=s.status, opens_at=s.opens_at,
                               closes_at=s.closes_at, response_count=counts.get(s.id, 0),
                               min_results=s.min_results) for s in repo.list_all(db, trash=trash)]


@router.get("/defaults", dependencies=[Depends(feature_on)])
def survey_defaults(p: Principal = Depends(require(P.SURVEY_MANAGE)), db: Session = Depends(get_db)):
    return {"min_results": get_settings(db)["survey_min_results"]}


@router.post("", response_model=SurveyEditorOut, status_code=201, dependencies=[Depends(feature_on)])
def create(body: SurveyCreateIn, p: Principal = Depends(require(P.SURVEY_MANAGE)),
                     db: Session = Depends(get_db)):
    return svc.create(db, p.user, body.title, body.description, _q(body.questions),
                      body.opens_at, body.closes_at, body.min_results,
                      course_name=body.course_name, semester=body.semester, access_mode=body.access_mode)


@router.get("/{survey_id}", response_model=SurveyEditorOut, dependencies=[Depends(feature_on)])
def get_one(survey_id: DbInt, p: Principal = Depends(require(P.SURVEY_MANAGE)),
                     db: Session = Depends(get_db)):
    return svc.get(db, survey_id)


@router.patch("/{survey_id}", response_model=SurveyEditorOut, dependencies=[Depends(feature_on)])
def update(survey_id: DbInt, body: SurveyUpdateIn, p: Principal = Depends(require(P.SURVEY_MANAGE)),
           db: Session = Depends(get_db)):
    fs = body.model_fields_set - {"expected_revision"}
    return svc.update(db, p.user, survey_id, title=body.title, description=body.description,
                      questions=_q(body.questions) if body.questions is not None else None,
                      opens_at=body.opens_at, closes_at=body.closes_at, min_results=body.min_results,
                      course_name=body.course_name, semester=body.semester, fields_set=set(fs),
                      access_mode=body.access_mode, expected_revision=body.expected_revision)


@router.post("/{survey_id}/publish", response_model=SurveyEditorOut, dependencies=[Depends(feature_on)])
def publish(survey_id: DbInt, body: SurveyRevisionIn | None = None, p: Principal = Depends(require(P.SURVEY_MANAGE)),
                     db: Session = Depends(get_db)):
    return svc.publish(db, p.user, survey_id, expected_revision=body.expected_revision if body else None)


@router.post("/{survey_id}/close", response_model=SurveyEditorOut, dependencies=[Depends(feature_on)])
def close(survey_id: DbInt, body: SurveyRevisionIn | None = None, p: Principal = Depends(require(P.SURVEY_MANAGE)),
                     db: Session = Depends(get_db)):
    return svc.close(db, p.user, survey_id, expected_revision=body.expected_revision if body else None)


@router.post("/{survey_id}/duplicate", response_model=SurveyEditorOut, status_code=201,
             dependencies=[Depends(feature_on)])
def duplicate(survey_id: DbInt, p: Principal = Depends(require(P.SURVEY_MANAGE)),
                     db: Session = Depends(get_db)):
    return svc.duplicate(db, p.user, survey_id)


@router.delete("/{survey_id}", status_code=204, dependencies=[Depends(feature_on)])
def delete(survey_id: DbInt, p: Principal = Depends(require(P.SURVEY_MANAGE)),
                     db: Session = Depends(get_db)):
    management.manage_survey(db, p.user, survey_id, "trash")


@router.get("/{survey_id}/results", dependencies=[Depends(feature_on)])
def results(survey_id: DbInt, p: Principal = Depends(require(P.SURVEY_RESULTS)),
                     db: Session = Depends(get_db)):
    result = svc.results(db, survey_id)
    record_access(db, p.id, "survey.results.read", "survey", survey_id,
                  ids=[survey_id], fields=["aggregate"] if result["hidden"] else ["aggregate", "responses"],
                  outcome="threshold_hidden" if result["hidden"] else "provided")
    return result


@router.get("/{survey_id}/export.xlsx", dependencies=[Depends(feature_on)])
def export(survey_id: DbInt, p: Principal = Depends(require(P.EXPORT)),
                     db: Session = Depends(get_db)):
    s, header, data, summary = svc.export_rows(db, survey_id)
    content = build_workbook([("요약", ["문항", "선택지", "값"], summary), ("응답", header, data)])
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    record_access(db, p.id, "survey.export", "survey", s.id, ids=[s.id],
                  fields=["aggregate", "responses"], format="xlsx", outcome="generated")
    return HttpResponse(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="survey-{s.id}-{stamp}.xlsx"'})


# ── 학생 ──
@router.get("/student/list", response_model=list[SurveyStudentListOut], dependencies=[Depends(feature_on)])
def student_list(p: Principal = Depends(require(P.SURVEY_RESPOND)),
                     db: Session = Depends(get_db)):
    return [SurveyStudentListOut(id=s.id, title=s.title, description=s.description,
                                 access_mode=s.access_mode, public_token=s.public_token,
                                 course_name=s.course_name, semester=s.semester, status=s.status,
                                 opens_at=s.opens_at, closes_at=s.closes_at, is_open=opened, participated=done)
            for s, done, opened in svc.list_for_student(db, p.user)]


@router.get("/student/{survey_id}", response_model=SurveyStudentOut, dependencies=[Depends(feature_on)])
def student_get(survey_id: DbInt, p: Principal = Depends(require(P.SURVEY_RESPOND)),
                     db: Session = Depends(get_db)):
    s, done = svc.get_for_student(db, p.user, survey_id)
    base = SurveyOut.model_validate(s).model_dump()
    return SurveyStudentOut(**base, participated=done, is_open=svc.is_open(s, datetime.now(timezone.utc)))


@router.post("/{survey_id}/responses", status_code=201, dependencies=[Depends(feature_on)])
def submit(survey_id: DbInt, body: SubmitIn, p: Principal = Depends(require(P.SURVEY_RESPOND)),
           db: Session = Depends(get_db)):
    svc.submit(db, p.user, survey_id, body.answers)
    return {"ok": True, "message": "응답이 익명으로 제출되었습니다"}


def _manage(db, p, sid, action, body: SurveyTrashIn | None):
    body = body or SurveyTrashIn()
    management.manage_survey(db, p.user, sid, action,
                             confirmation=body.confirmation if isinstance(body, SurveyPurgeIn) else "",
                             expected_count=body.response_count, expected_revision=body.expected_revision,
                             expected_updated_at=body.expected_updated_at)


@router.post("/{sid}/trash", status_code=204, dependencies=[Depends(feature_on)])
def trash_survey(sid: DbInt, body: SurveyTrashIn | None = None, p: Principal = Depends(require(P.SURVEY_MANAGE)),
                     db: Session = Depends(get_db)):
    _manage(db, p, sid, "trash", body)


@router.post("/{sid}/restore", status_code=204, dependencies=[Depends(feature_on)])
def restore_survey(sid: DbInt, body: SurveyTrashIn | None = None, p: Principal = Depends(require(P.SURVEY_MANAGE)),
                     db: Session = Depends(get_db)):
    _manage(db, p, sid, "restore", body)


@router.post("/{sid}/purge", status_code=204, dependencies=[Depends(feature_on)])
def purge_survey(sid: DbInt, body: SurveyPurgeIn, p: Principal = Depends(require(P.SURVEY_MANAGE)),
                     db: Session = Depends(get_db)):
    _manage(db, p, sid, "purge", body)
