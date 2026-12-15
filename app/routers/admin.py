"""관리자 전용: 사용자·역할, 운영 설정, 감사 기록."""
from __future__ import annotations

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from app.core.auth import Principal, require
from app.core.permissions import P
from app.db import get_db
from app.repositories import audit as audit_repo
from app.repositories import users as users_repo
from app.schemas.inputs import DbInt, DbText
from app.schemas.users import ActiveChangeIn, AuditOut, RoleChangeIn, UserOut, UserPage, UserSearchIn
from app.services import settings_service, user_service
from app.services.access_audit import record as record_access

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/users", response_model=list[UserOut])
def list_users(role: DbText | None = None, q: DbText | None = None,
               p: Principal = Depends(require(P.USER_MANAGE)), db: Session = Depends(get_db)):
    return users_repo.list_users(db, role, q, recent_first=True)


@router.post("/users/search", response_model=UserPage)
def search_users(body: UserSearchIn, p: Principal = Depends(require(P.USER_MANAGE)),
                 db: Session = Depends(get_db)):
    return {"items": users_repo.list_users(db, body.role, body.q, recent_first=True,
                                           offset=body.offset, limit=body.limit),
            "total": users_repo.count_users(db, body.role, body.q)}


@router.put("/users/{user_id}/role", response_model=UserOut)
def change_role(user_id: DbInt, body: RoleChangeIn,
                p: Principal = Depends(require(P.ROLE_MANAGE)), db: Session = Depends(get_db)):
    return user_service.change_role(db, p.user, user_id, body.role,
                                    expected_role=body.expected_role, expected_active=body.expected_active)


@router.put("/users/{user_id}/active", response_model=UserOut)
def change_active(user_id: DbInt, body: ActiveChangeIn,
                  p: Principal = Depends(require(P.USER_MANAGE)), db: Session = Depends(get_db)):
    return user_service.set_active(db, p.user, user_id, body.is_active,
                                   expected_role=body.expected_role, expected_active=body.expected_active)


@router.get("/settings")
def get_settings(p: Principal = Depends(require(P.SETTINGS_MANAGE)), db: Session = Depends(get_db)):
    return {"values": settings_service.get_settings(db), "specs": settings_service.describe()}


@router.get("/users/{user_id}/deletion-preview")
def deletion_preview(user_id: DbInt, p: Principal = Depends(require(P.USER_MANAGE)), db: Session = Depends(get_db)):
    return user_service.deletion_preview(db, p.user, user_id)


@router.delete("/users/{user_id}")
def delete_user(user_id: DbInt, p: Principal = Depends(require(P.USER_MANAGE)), db: Session = Depends(get_db)):
    user_service.delete_empty_student(db, p.user, user_id)
    return {"ok": True}


@router.put("/settings")
def put_settings(changes: dict = Body(...),
                 p: Principal = Depends(require(P.SETTINGS_MANAGE)), db: Session = Depends(get_db)):
    return {"values": settings_service.update_settings(db, p.id, changes)}


@router.get("/audit", response_model=list[AuditOut])
def audit(limit: int = 100, offset: DbInt = 0, action: DbText | None = None,
          before_id: int | None = Query(None, ge=1, le=2_147_483_647),
          p: Principal = Depends(require(P.AUDIT_VIEW)), db: Session = Depends(get_db)):
    result = audit_repo.list_logs(db, min(max(limit, 1), 500), max(offset, 0), action, before_id)
    record_access(db, p.id, "audit.read", "audit", ids=[item["id"] for item in result])
    return result
