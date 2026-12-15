from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, raiseload

from app.models import Answer, Participation, Question, Response, Survey


def get(db: Session, survey_id: int, lock: bool = False, include_deleted: bool = False, *,
        submitting: bool = False) -> Survey | None:
    stmt = select(Survey).where(Survey.id == survey_id)
    if not include_deleted:
        stmt = stmt.where(Survey.deleted_at.is_(None))
    if lock or submitting:
        # The public route loads the object while validating the cookie. Read it
        # again after any editor lock. Respondents can hold shared locks.
        stmt = stmt.with_for_update(read=submitting).execution_options(populate_existing=True)
    return db.execute(stmt).scalar_one_or_none()


def list_all(db: Session, trash: bool = False) -> list[Survey]:
    stmt = select(Survey).options(raiseload(Survey.questions)).where(
        Survey.deleted_at.is_not(None) if trash else Survey.deleted_at.is_(None))
    return list(db.execute(stmt.order_by(Survey.created_at.desc(), Survey.id.desc())).scalars())


def list_by_status(db: Session, statuses: tuple[str, ...]) -> list[Survey]:
    return list(db.execute(
        select(Survey).options(raiseload(Survey.questions)).where(
            Survey.status.in_(statuses), Survey.deleted_at.is_(None)).order_by(Survey.created_at.desc(), Survey.id.desc())
    ).scalars())


def response_counts(db: Session) -> dict[int, int]:
    rows = db.execute(select(Response.survey_id, func.count()).group_by(Response.survey_id)).all()
    return {sid: n for sid, n in rows}


def response_count(db: Session, survey_id: int) -> int:
    return db.execute(select(func.count()).select_from(Response).where(Response.survey_id == survey_id)).scalar_one()


def participated_survey_ids(db: Session, user_id: int) -> set[int]:
    return set(db.execute(select(Participation.survey_id).where(Participation.user_id == user_id)).scalars())


def answers_for(db: Session, survey_id: int) -> list[Answer]:
    return list(db.execute(
        select(Answer).join(Response, Response.id == Answer.response_id).where(Response.survey_id == survey_id)
    ).scalars())


def export_answers(db: Session, survey_id: int):
    # A submission with no optional answers still represents a response.
    return db.execute(select(Response.id, Answer.question_id, Answer.value).select_from(Response)
                      .outerjoin(Answer, Answer.response_id == Response.id).where(Response.survey_id == survey_id))


def replace_questions(survey: Survey, questions: list[Question]) -> None:
    survey.questions.clear()
    survey.questions.extend(questions)
