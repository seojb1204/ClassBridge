from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.auth import Principal, require
from app.core.errors import Forbidden
from app.core.features import require_suggestions, require_surveys
from app.core.permissions import P
from app.db import get_db
from app.schemas.inputs import InputModel
from app.services import analysis_service

router = APIRouter(prefix="/api/analysis", tags=["analysis"])


class AnalyzeIn(InputModel):
    source: Literal["suggestions", "survey"]
    survey_id: int | None = None


@router.post("")
def analyze(body: AnalyzeIn, request: Request, p: Principal = Depends(require(P.AI_ANALYZE)),
            db: Session = Depends(get_db)):
    st = request.app.state
    permission, check = ((P.SUGGESTION_READ, require_suggestions) if body.source == "suggestions"
                         else (P.SURVEY_RESULTS, require_surveys))
    if not p.can(permission):
        raise Forbidden("권한이 없습니다")
    check(request)
    if st.settings.ai_mode == "external":
        st.ai_limiter.hit(f"ai:{p.id}")
    return analysis_service.analyze(db, st.settings.ai_mode, st.ai_client, body.source, body.survey_id)
