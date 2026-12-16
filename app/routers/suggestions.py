from __future__ import annotations

import hashlib
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import case, or_, select
from sqlalchemy.orm import Session

from app.core.abuse import address_key
from app.core.auth import SESSION_COOKIE, Principal, require
from app.core.errors import Forbidden, NotFound
from app.core.features import require_suggestions as feature_on
from app.core.permissions import P
from app.db import get_db
from app.models.suggestion import Suggestion, SuggestionReply
from app.repositories import suggestions as repo
from app.schemas.inputs import DbInt, DbText, InputModel
from app.services import feedback_management as management
from app.services import suggestion_board as board
from app.services import suggestion_service as svc

router = APIRouter(prefix="/api/suggestions", tags=["suggestions"])
Category = Literal["lecture", "assignment", "exam", "facility", "other"]


class SuggestionIn(InputModel):
    model_config = {"extra": "forbid"}

    category: Category
    content: str = Field(max_length=4000)
    title: str = Field(max_length=100)
    pin: str = Field(pattern=r"^[0-9]{4,6}$", strict=True, repr=False)
    is_public: bool = Field(strict=True)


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


class StatusIn(InputModel):
    status: Literal["new", "reviewed", "archived"]
    expected_status: Literal["new", "reviewed", "archived"] | None = None


class InternalNoteOut(ReplyOut):
    legacy: bool


class StaffSuggestionOut(SuggestionOut):
    board_number: str | None
    title: str | None
    withdrawn: bool | None
    revision: int | None
    can_reply_to_receipt: bool
    internal_notes: list[InternalNoteOut]


class BoardNumber(InputModel):
    number: str = Field(pattern=r"^[1-9][0-9]{4}(?:[0-9]{3})?$")

    model_config = {"extra": "forbid"}


class Unlock(BoardNumber):
    pin: str = Field(pattern=r"^[0-9]{4,6}$", strict=True, repr=False)


class Edit(Unlock):
    action: Literal["edit"]
    revision: DbInt = Field(ge=1)
    title: str = Field(max_length=100)
    content: str = Field(max_length=4000)
    category: Category


class Withdraw(Unlock):
    action: Literal["delete"]
    revision: DbInt = Field(ge=1)


def reject_session(request):
    if any(key in request.cookies for key in {SESSION_COOKIE, "cb_session", "__Host-ds_class"}) or any(
        key in request.headers for key in ("authorization", "x-csrf-token")
    ):
        raise Forbidden("로그인 정보가 포함되어 중단했습니다. 비공개 창에서 다시 열어 주세요.")


def guest_request(request):
    reject_session(request)
    if request.headers.get("X-Anonymous-Submit") != "1":
        raise Forbidden("익명 건의 화면을 다시 열어 주세요.")


@router.post("/anonymous", status_code=201, dependencies=[Depends(feature_on)])
def submit_anonymous(body: SuggestionIn, request: Request, db: Session = Depends(get_db)):
    guest_request(request)
    state = request.app.state
    state.guest_suggestion_limiter.hit(address_key(request, "board-submit"))
    number = board.create(db, body, state.settings.secret_key)
    return {"ok": True, "number": number}


@router.get("/board", dependencies=[Depends(feature_on)])
def board_list(request: Request, offset: int = Query(0, ge=0, le=1000000),
               db: Session = Depends(get_db)):
    reject_session(request)
    rows = db.execute(select(
        Suggestion.board_number.label("number"), Suggestion.submitted_on, Suggestion.is_public,
        case((Suggestion.is_public.is_(True), Suggestion.title)).label("title"),
        Suggestion.status, board.visible_reply().label("answered"),
    ).where(Suggestion.board_number.is_not(None), Suggestion.deleted_on.is_(None))
        .order_by(Suggestion.submitted_on.desc(), Suggestion.board_number).offset(offset).limit(21)).mappings().all()
    return {"items": [dict(row) for row in rows[:20]], "more": len(rows) > 20}


def authorize_board(request, db, body):
    state = request.app.state
    state.board_pin_limiter.hit(address_key(request, "board-pin"))
    return board.authorize(db, body, state.settings.secret_key)


@router.post("/board/read", dependencies=[Depends(feature_on)])
def read_post(body: BoardNumber | Unlock, request: Request, db: Session = Depends(get_db)):
    guest_request(request)
    if isinstance(body, Unlock):
        item = authorize_board(request, db, body)
    else:
        item = board.load(db, body.number)
        if not item.is_public:
            raise Forbidden("비밀글 비밀번호를 입력해 주세요.", code="private_post")
    visible = visible_items(db, [item])[0]
    result = dict(number=item.board_number, title=item.title, revision=item.revision,
                  **visible.model_dump(exclude={"id", "deleted_on", "replies"}),
                  replies=[r.model_dump(exclude={"id"}) for r in visible.replies])
    if isinstance(body, Unlock):
        db.commit()
    return result


@router.post("/board/change", dependencies=[Depends(feature_on)])
def change_post(body: Edit | Withdraw, request: Request, db: Session = Depends(get_db)):
    guest_request(request)
    item = authorize_board(request, db, body)
    board.update(db, item, body)
    return {"ok": True}

@router.get("", response_model=list[StaffSuggestionOut], dependencies=[Depends(feature_on)])
def search(status: DbText | None = None, category: DbText | None = None, limit: int = 100, offset: DbInt = 0,
           trash: bool = False, order: Literal["newest", "oldest"] = "newest",
           p: Principal = Depends(require(P.SUGGESTION_READ)),
                     db: Session = Depends(get_db)):
    return staff_items(db, repo.search(db, status, category, min(max(limit, 1), 100), max(offset, 0),
                                      trash=trash, order=order))


class SearchIn(InputModel):
    query: str = Field(default="", max_length=200)
    status: Literal["new", "reviewed", "archived"] | None = None
    category: Category | None = None
    order: Literal["newest", "oldest"] = "newest"
    trash: bool = False
    limit: int = Field(default=50, ge=1, le=100)
    offset: int = Field(default=0, ge=0, le=2_147_483_647)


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
def set_status(suggestion_id: DbText, body: StatusIn, p: Principal = Depends(require(P.SUGGESTION_READ)),
               db: Session = Depends(get_db)):
    return svc.set_status(db, suggestion_id, body.status, expected=body.expected_status, actor=p.user)


def _rows(ids):
    return (select(SuggestionReply).where(SuggestionReply.suggestion_id.in_(ids))
            .order_by(SuggestionReply.created_on, SuggestionReply.id))


def staff_items(db, items):
    result = {item.id: StaffSuggestionOut(
        **SuggestionOut.model_validate(item).model_dump(),
        board_number=item.board_number, title=item.title, withdrawn=item.withdrawn, revision=item.revision,
        can_reply_to_receipt=not item.is_public and bool(item.receipt_hash or item.board_number), internal_notes=[],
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
        private_ids = [item.id for item in items if not item.is_public and (item.receipt_hash or item.board_number)]
        visible = or_(
            SuggestionReply.suggestion_id.in_(public_ids) &
            or_(SuggestionReply.audience.is_(None), SuggestionReply.audience == "public"),
            SuggestionReply.suggestion_id.in_(private_ids) & (SuggestionReply.audience == "receipt"),
        )
        for row in db.scalars(_rows(list(result)).where(visible)):
            result[row.suggestion_id].replies.append(ReplyOut.model_validate(row))
    return list(result.values())


@router.get("/public", response_model=list[SuggestionOut], dependencies=[Depends(feature_on)])
def public_board(limit: int = 50, offset: DbInt = 0,
                 p: Principal = Depends(require(P.SLOT_VIEW)),
                     db: Session = Depends(get_db)):
    return visible_items(db, repo.search(db, None, None, min(max(limit, 1), 100), max(offset, 0), public_only=True))


class ReplyIn(InputModel):
    content: str = Field(min_length=1, max_length=2000)
    audience: Literal["staff", "receipt", "public"] | None = None


class PurgeIn(InputModel):
    confirmation: str



class EmptyTrashIn(InputModel):
    confirmation: Literal["영구 삭제"]
    ids: list[str] = Field(max_length=10000)


@router.get("/trash/preview", dependencies=[Depends(feature_on)])
def preview_trash(p: Principal = Depends(require(P.SUGGESTION_READ)), db: Session = Depends(get_db)):
    return management.trash_snapshot(db)


@router.post("/trash/empty", dependencies=[Depends(feature_on)])
def empty_trash(body: EmptyTrashIn, p: Principal = Depends(require(P.SUGGESTION_READ)),
                db: Session = Depends(get_db)):
    return management.empty_suggestion_trash(db, p.user, body.ids, body.confirmation)

class DeleteSelectedTrashIn(InputModel):
    confirmation: Literal["영구 삭제"]
    ids: list[str] = Field(min_length=1, max_length=10000)


@router.post("/trash/delete-selected", dependencies=[Depends(feature_on)])
def delete_selected_trash(body: DeleteSelectedTrashIn, p: Principal = Depends(require(P.SUGGESTION_READ)),
                          db: Session = Depends(get_db)):
    return management.delete_selected_suggestion_trash(db, p.user, body.ids, body.confirmation)


@router.post("/{sid}/replies", response_model=ReplyOut, status_code=201, dependencies=[Depends(feature_on)])
def add_reply(sid: DbText, body: ReplyIn, p: Principal = Depends(require(P.SUGGESTION_READ)),
                     db: Session = Depends(get_db)):
    return management.reply(db, p.user, sid, body.content, body.audience)


@router.post("/{sid}/trash", status_code=204, dependencies=[Depends(feature_on)])
def trash_suggestion(sid: DbText, p: Principal = Depends(require(P.SUGGESTION_READ)),
                     db: Session = Depends(get_db)):
    management.manage_suggestion(db, p.user, sid, "trash")


@router.post("/{sid}/restore", status_code=204, dependencies=[Depends(feature_on)])
def restore_suggestion(sid: DbText, p: Principal = Depends(require(P.SUGGESTION_READ)),
                     db: Session = Depends(get_db)):
    management.manage_suggestion(db, p.user, sid, "restore")


@router.post("/{sid}/purge", status_code=204, dependencies=[Depends(feature_on)])
def purge_suggestion(sid: DbText, body: PurgeIn, p: Principal = Depends(require(P.SUGGESTION_READ)),
                     db: Session = Depends(get_db)):
    management.manage_suggestion(db, p.user, sid, "purge", body.confirmation)


class ReceiptIn(InputModel):
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


@router.post("/receipt", response_model=SuggestionOut, dependencies=[Depends(feature_on)])
def receipt(body: ReceiptIn, request: Request, response: Response, db: Session = Depends(get_db)):
    reject_session(request)
    # Bearer capability in request body, never URL/access log. No account lookup.
    response.headers["Cache-Control"] = "no-store"
    item = db.scalar(select(Suggestion).where(
        Suggestion.receipt_hash == hashlib.sha256(body.token.encode()).hexdigest(),
        Suggestion.deleted_on.is_(None)))
    if item is None:
        raise NotFound("확인 링크가 올바르지 않거나 더 이상 조회할 수 없습니다")
    return visible_items(db, [item])[0]
