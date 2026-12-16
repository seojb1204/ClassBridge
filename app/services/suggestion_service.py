"""익명 건의함.

- 건의 레코드는 작성자 ID·제출 시각·IP를 저장하지 않는다 (제출 날짜만).
- 별도 비연결 알림에는 즉시 확인 가능한 시각이 남으므로 시간적 익명성은 보장하지 않는다.
- 제출 횟수 제한은 없지만, 메모리 기반 속도 제한으로 자동화된 폭주만 막는다.
  속도 제한 키는 접속 주소로 계산한 임시 키이며, 제출 내용과 함께 저장되지 않는다.
"""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from app.core.errors import BadRequest, Conflict, NotFound
from app.models import Suggestion
from app.repositories import audit
from app.repositories import suggestions as repo

MAX_LEN = 2000
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
STATUSES = ("new", "reviewed", "archived")


def clean_content(raw: str) -> str:
    text = _CTRL.sub("", raw or "").strip()
    if not text:
        raise BadRequest("내용을 입력하세요")
    if len(text) > MAX_LEN:
        raise BadRequest(f"건의 내용은 {MAX_LEN}자 이하입니다")
    return text


def search(db: Session, status: str | None, category: str | None, limit: int = 100, offset: int = 0):
    if status and status not in STATUSES:
        raise BadRequest("상태 값이 올바르지 않습니다")
    return repo.search(db, status, category, min(max(limit, 1), 500), max(offset, 0))


def set_status(db: Session, suggestion_id: str, status: str, *, expected=None, actor=None) -> Suggestion:
    if status not in STATUSES:
        raise BadRequest("상태 값이 올바르지 않습니다")
    s = db.get(Suggestion, suggestion_id, with_for_update=True)
    if s is None or s.deleted_on is not None:
        raise NotFound("건의를 찾을 수 없습니다")
    if expected is not None and expected != s.status:
        raise Conflict("건의 처리 상태가 변경되었습니다. 최신 내용을 확인해 주세요", code="stale_suggestion")
    previous = s.status
    s.status = status
    audit.add(db, actor.id if actor else None, "suggestion.status_change", "suggestion", s.id,
                   {"from": previous, "to": status})
    db.commit()
    return s


def stats(db: Session) -> dict:
    by_status = repo.counts_by(db, Suggestion.status)
    return {
        "by_category": repo.counts_by(db, Suggestion.category),
        "by_status": by_status,
        "total": sum(by_status.values()),
    }
