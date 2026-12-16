"""Guest board. No account lookup, author identifiers or PINs in responses."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import timedelta

from sqlalchemy import or_, select, text
from sqlalchemy.exc import IntegrityError

from app.core.errors import BadRequest, Conflict, Forbidden, NotFound, TooManyRequests
from app.db import utcnow
from app.models.suggestion import Suggestion, SuggestionReply
from app.services import suggestion_notifications
from app.services.suggestion_service import clean_content
from app.timeutil import kst_date

LOCK_MESSAGE = "비밀번호를 5회 잘못 입력했습니다. 잠금 시작 후 10분 뒤에 다시 시도해 주세요."


def _hash(secret, sid, pin):
    # A random UUID per post is the salt. The separate server secret prevents
    # offline enumeration of the short PIN space from a database copy alone.
    key = hmac.digest(secret.encode(), b"board-pin-v1:" + pin.encode("ascii"), "sha256")
    return hashlib.pbkdf2_hmac("sha256", key, sid.encode("ascii"), 600_000).hex()


def create(db, body, secret, *, now=None):
    pin = body.pin
    if len(set(pin)) == 1 or pin in "012345678901234" or pin in "987654321098765":
        raise BadRequest("같은 숫자만 쓰거나 연속된 숫자는 사용할 수 없습니다.")
    title = clean_title(body.title)
    content = clean_content(body.content)
    sid = str(uuid.uuid4())
    hashed = _hash(secret, sid, pin)
    for _ in range(5):
        # Random rather than sequential to avoid exposing same-day submission order.
        number = str(10_000_000 + secrets.randbelow(90_000_000))
        now = now or utcnow()
        item = Suggestion(id=sid, category=body.category, title=title, content=content,
                          is_public=body.is_public, submitted_on=kst_date(now), board_number=number,
                          pin_hash=hashed, pin_failures=0, revision=1, withdrawn=False)
        db.add(item)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            if db.scalar(select(Suggestion.id).where(Suggestion.board_number == number)):
                continue
            raise
        suggestion_notifications.enqueue(db, now)
        db.commit()
        return number
    raise Conflict("글 번호를 발급하지 못했습니다. 다시 시도해 주세요.")


def clean_title(value):
    if not value.strip():
        raise BadRequest("제목을 입력해 주세요.")
    return " ".join(clean_content(value).split())


def visible_reply():
    return select(SuggestionReply.id).where(
        SuggestionReply.suggestion_id == Suggestion.id,
        or_(Suggestion.is_public.is_(True) & (SuggestionReply.audience == "public"),
            Suggestion.is_public.is_(False) & (SuggestionReply.audience == "receipt")),
    ).exists()


def load(db, number, *, lock=False):
    stmt = select(Suggestion).where(Suggestion.board_number == number, Suggestion.deleted_on.is_(None))
    if lock:
        if db.get_bind().dialect.name == "sqlite":
            db.execute(text("BEGIN IMMEDIATE"))
        stmt = stmt.with_for_update()
    item = db.scalar(stmt)
    if item is None:
        raise NotFound("삭제되었거나 없는 글입니다.")
    return item


def authorize(db, body, secret):
    item = load(db, body.number, lock=True)
    if not item.pin_hash:
        raise Forbidden("확인할 수 없는 글입니다.")
    if item.locked_until:
        if item.locked_until > utcnow():
            raise TooManyRequests(LOCK_MESSAGE)
        item.locked_until = None
        item.pin_failures = 0
    if not hmac.compare_digest(item.pin_hash, _hash(secret, item.id, body.pin)):
        item.pin_failures = (item.pin_failures or 0) + 1
        remaining = 5 - item.pin_failures
        if not remaining:
            item.locked_until = utcnow() + timedelta(minutes=10)
        db.commit()
        if not remaining:
            raise TooManyRequests(LOCK_MESSAGE)
        raise Forbidden(f"비밀번호가 맞지 않습니다. 남은 시도 {remaining}회")
    item.pin_failures = 0
    return item


def update(db, item, body):
    if body.revision != item.revision:
        raise Conflict("글이 변경되었습니다. 다시 열어 주세요.")
    if body.action == "delete":
        item.withdrawn = True
        item.deleted_on = kst_date(utcnow())
    else:
        if db.scalar(select(visible_reply()).select_from(Suggestion).where(Suggestion.id == item.id)):
            raise Conflict("답변이 등록된 글은 수정할 수 없습니다.")
        item.title = clean_title(body.title)
        item.content = clean_content(body.content)
        item.category = body.category
    item.revision += 1
    db.commit()
