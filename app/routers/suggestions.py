from __future__ import annotations

import hashlib
import hmac
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.auth import SESSION_COOKIE, Principal, require
from app.core.client_ip import client_address
from app.core.errors import FeatureDisabled, Forbidden, NotFound
from app.core.permissions import P
from app.db import get_db, utcnow
from app.models.suggestion import Suggestion, SuggestionReply
from app.repositories import suggestions as repo
from app.services import feedback_management as management
from app.services import suggestion_service as svc

router = APIRouter(prefix="/api/suggestions", tags=["suggestions"])
Category = Literal["lecture", "assignment", "exam", "facility", "other"]


def feature_on(request: Request) -> None:
    if not request.app.state.settings.feature_suggestions:
        raise FeatureDisabled("건의함 기능이 비활성화되어 있습니다 (운영 보안 검토 후 활성화)")


class SuggestionIn(BaseModel):
    category: Category
    content: str = Field(max_length=4000)
    is_public: bool = False


class ReplyOut(BaseModel):
    id: str
    content: str
    created_on: date

    model_config = {"from_attributes": True}


class SuggestionOut(BaseModel):
    id: str
    category: str
    content: str
    submitted_on: date
    status: str
    is_public: bool
    deleted_on: date | None
    replies: list[ReplyOut] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class StatusIn(BaseModel):
    status: Literal["new", "reviewed", "archived"]
    expected_status: Literal["new", "reviewed", "archived"] | None = None


class InternalNoteOut(ReplyOut):
    legacy: bool


class StaffSuggestionOut(SuggestionOut):
    can_reply_to_receipt: bool
    internal_notes: list[InternalNoteOut]


@router.post("", status_code=201, dependencies=[Depends(feature_on)])
def submit(body: SuggestionIn, request: Request, p: Principal = Depends(require(P.SUGGESTION_SUBMIT)),
           db: Session = Depends(get_db)):
    st = request.app.state
    token = svc.submit(db, st.suggestion_limiter, st.settings.secret_key, p.user, body.category, body.content,
               is_public=body.is_public)
    return {"ok": True, "message": "건의가 익명으로 접수되었습니다", "receipt_token": token}


@router.post("/anonymous", status_code=201, dependencies=[Depends(feature_on)])
def submit_anonymous(body: SuggestionIn, request: Request, db: Session = Depends(get_db)):
    if SESSION_COOKIE in request.cookies or request.headers.get("X-Anonymous-Submit") != "1":
        raise Forbidden("익명 건의 화면을 다시 열어 주세요")
    if body.is_public:
        # Without an account there is no accountability for public posts: guests may
        # only send private suggestions. Logged-in users can still choose public.
        raise Forbidden("로그인하지 않은 건의는 교수자·관리자에게만 전달됩니다. 공개 게시는 로그인 후 이용해 주세요.",
                        code="guest_public_forbidden")
    state = request.app.state
    address = client_address(request, state.settings.trusted_proxy_hops)
    key = hmac.new(state.settings.secret_key.encode(), address.encode(), hashlib.sha256).hexdigest()
    state.guest_suggestion_limiter.hit(key)
    token = svc.save(db, body.category, svc.clean_content(body.content), False, utcnow())
    return {"ok": True, "message": "건의가 익명으로 접수되었습니다", "receipt_token": token}


@router.get("", response_model=list[StaffSuggestionOut], dependencies=[Depends(feature_on)])
def search(status: str | None = None, category: str | None = None, limit: int = 100, offset: int = 0,
           trash: bool = False, order: Literal["newest", "oldest"] = "newest",
           p: Principal = Depends(require(P.SUGGESTION_READ)),
                     db: Session = Depends(get_db)):
    return staff_items(db, repo.search(db, status, category, min(max(limit, 1), 100), max(offset, 0),
                                      trash=trash, order=order))


class SearchIn(BaseModel):
    query: str = Field(default="", max_length=200)
    status: Literal["new", "reviewed", "archived"] | None = None
    category: Category | None = None
    order: Literal["newest", "oldest"] = "newest"
    trash: bool = False
    limit: int = Field(default=50, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


@router.post("/search", response_model=list[StaffSuggestionOut], dependencies=[Depends(feature_on)])
def search_content(body: SearchIn, p: Principal = Depends(require(P.SUGGESTION_READ)),
                   db: Session = Depends(get_db)):
    # Search terms stay out of URLs/access logs; never persist them or send to AI.
    return staff_items(db, repo.search(db, body.status, body.category, body.limit, body.offset,
                                      trash=body.trash, query=body.query, order=body.order))


@router.get("/stats", dependencies=[Depends(feature_on)])
def stats(p: Principal = Depends(require(P.SUGGESTION_READ)),
                     db: Session = Depends(get_db)):
    return svc.stats(db)


@router.put("/{suggestion_id}/status", response_model=SuggestionOut, dependencies=[Depends(feature_on)])
def set_status(suggestion_id: str, body: StatusIn, p: Principal = Depends(require(P.SUGGESTION_READ)),
               db: Session = Depends(get_db)):
    return svc.set_status(db, suggestion_id, body.status, expected=body.expected_status, actor=p.user)


def _rows(ids):
    return (select(SuggestionReply).where(SuggestionReply.suggestion_id.in_(ids))
            .order_by(SuggestionReply.created_on, SuggestionReply.id))


def staff_items(db, items):
    result = {item.id: StaffSuggestionOut(
        **SuggestionOut.model_validate(item).model_dump(),
        can_reply_to_receipt=not item.is_public and bool(item.receipt_hash), internal_notes=[],
    ) for item in items}
    if result:
        for row in db.scalars(_rows(list(result))):
            dest = result[row.suggestion_id]
            if row.audience in ((None, "public") if dest.is_public else ("receipt",)):
                dest.replies.append(ReplyOut.model_validate(row))
            else:
                dest.internal_notes.append(InternalNoteOut(
                    **ReplyOut.model_validate(row).model_dump(), legacy=row.audience is None))
    return list(result.values())


def visible_items(db, items):
    # Exclude internal text at query time, even when the private receipt is valid.
    result = {item.id: SuggestionOut.model_validate(item) for item in items}
    if result:
        public_ids = [item.id for item in items if item.is_public]
        private_ids = [item.id for item in items if not item.is_public and item.receipt_hash]
        visible = or_(
            SuggestionReply.suggestion_id.in_(public_ids) &
            or_(SuggestionReply.audience.is_(None), SuggestionReply.audience == "public"),
            SuggestionReply.suggestion_id.in_(private_ids) & (SuggestionReply.audience == "receipt"),
        )
        for row in db.scalars(_rows(list(result)).where(visible)):
            result[row.suggestion_id].replies.append(ReplyOut.model_validate(row))
    return list(result.values())


@router.get("/public", response_model=list[SuggestionOut], dependencies=[Depends(feature_on)])
def public_board(limit: int = 50, offset: int = 0,
                 p: Principal = Depends(require(P.SLOT_VIEW)),
                     db: Session = Depends(get_db)):
    return visible_items(db, repo.search(db, None, None, min(max(limit, 1), 100), max(offset, 0), public_only=True))


class ReplyIn(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
    audience: Literal["staff", "receipt", "public"] | None = None


class PurgeIn(BaseModel):
    confirmation: str



class EmptyTrashIn(BaseModel):
    confirmation: Literal["영구 삭제"]
    ids: list[str] = Field(max_length=10000)


@router.get("/trash/preview", dependencies=[Depends(feature_on)])
def preview_trash(p: Principal = Depends(require(P.SUGGESTION_READ)), db: Session = Depends(get_db)):
    return management.trash_snapshot(db)


@router.post("/trash/empty", dependencies=[Depends(feature_on)])
def empty_trash(body: EmptyTrashIn, p: Principal = Depends(require(P.SUGGESTION_READ)),
                db: Session = Depends(get_db)):
    return management.empty_suggestion_trash(db, p.user, body.ids, body.confirmation)

class DeleteSelectedTrashIn(BaseModel):
    confirmation: Literal["영구 삭제"]
    ids: list[str] = Field(min_length=1, max_length=10000)


@router.post("/trash/delete-selected", dependencies=[Depends(feature_on)])
def delete_selected_trash(body: DeleteSelectedTrashIn, p: Principal = Depends(require(P.SUGGESTION_READ)),
                          db: Session = Depends(get_db)):
    return management.delete_selected_suggestion_trash(db, p.user, body.ids, body.confirmation)


@router.post("/{sid}/replies", response_model=ReplyOut, status_code=201, dependencies=[Depends(feature_on)])
def add_reply(sid: str, body: ReplyIn, p: Principal = Depends(require(P.SUGGESTION_READ)),
                     db: Session = Depends(get_db)):
    return management.reply(db, p.user, sid, body.content, body.audience)


@router.post("/{sid}/trash", status_code=204, dependencies=[Depends(feature_on)])
def trash_suggestion(sid: str, p: Principal = Depends(require(P.SUGGESTION_READ)),
                     db: Session = Depends(get_db)):
    management.manage_suggestion(db, p.user, sid, "trash")


@router.post("/{sid}/restore", status_code=204, dependencies=[Depends(feature_on)])
def restore_suggestion(sid: str, p: Principal = Depends(require(P.SUGGESTION_READ)),
                     db: Session = Depends(get_db)):
    management.manage_suggestion(db, p.user, sid, "restore")


@router.post("/{sid}/purge", status_code=204, dependencies=[Depends(feature_on)])
def purge_suggestion(sid: str, body: PurgeIn, p: Principal = Depends(require(P.SUGGESTION_READ)),
                     db: Session = Depends(get_db)):
    management.manage_suggestion(db, p.user, sid, "purge", body.confirmation)


class ReceiptIn(BaseModel):
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


@router.post("/receipt", response_model=SuggestionOut, dependencies=[Depends(feature_on)])
def receipt(body: ReceiptIn, response: Response, db: Session = Depends(get_db)):
    # Bearer capability in request body, never URL/access log. No account lookup.
    response.headers["Cache-Control"] = "no-store"
    item = db.scalar(select(Suggestion).where(
        Suggestion.receipt_hash == hashlib.sha256(body.token.encode()).hexdigest(),
        Suggestion.deleted_on.is_(None)))
    if item is None:
        raise NotFound("확인 링크가 올바르지 않거나 더 이상 조회할 수 없습니다")
    return visible_items(db, [item])[0]
