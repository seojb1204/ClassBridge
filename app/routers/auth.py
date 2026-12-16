"""로그인/로그아웃 및 현재 사용자 정보."""
from __future__ import annotations

import hmac
import math
import re
import secrets
from html import escape
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy.orm import Session

from app.core.abuse import address_key
from app.core.auth import (
    SESSION_COOKIE,
    Principal,
    clear_session_cookie,
    create_session,
    delete_session,
    require_login,
    set_session_cookie,
)
from app.core.errors import Conflict, Forbidden, NotFound, Unauthorized
from app.core.identity import VerifiedIdentity
from app.core.permissions import permissions_for
from app.db import get_db, utcnow
from app.dongseol import Broker, digest, enabled
from app.infra import google_oauth
from app.public_notice import NOTICE_VERSION, render_notice
from app.repositories import users as users_repo
from app.schemas.users import DevLoginIn, MeOut
from app.services import user_service

broker = Broker('class', SESSION_COOKIE)
router = APIRouter()
OAUTH_COOKIE = "cb_oauth"


def _signer(request: Request) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(request.app.state.settings.secret_key, salt="oauth-state")


def _start_session(request: Request, db: Session, user, response, *, remember: bool = False) -> None:
    s = request.app.state.settings
    ttl_hours = 30 * 24 if remember else s.session_ttl_hours
    raw, _ = create_session(db, user, ttl_hours)
    db.commit()
    set_session_cookie(response, raw, s.cookie_secure, ttl_hours)


@router.get("/auth/google/login", include_in_schema=False)
def google_login(request: Request, survey: str = "", remember: bool = False):
    request.app.state.auth_limiter.hit(address_key(request, "google-login"))
    s = request.app.state.settings
    if enabled():
        return broker.start(request)
    if not s.google_client_id:
        raise NotFound("Google 로그인이 설정되지 않았습니다")
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    resp = RedirectResponse(google_oauth.build_auth_url(s, state, nonce), status_code=302)
    payload = {"state": state, "nonce": nonce, "remember": remember}
    if re.fullmatch(r"[1-9][0-9]{0,9}", survey):
        payload["survey"] = survey
    resp.set_cookie(OAUTH_COOKIE, _signer(request).dumps(payload),
                    max_age=600, httponly=True, secure=s.cookie_secure, samesite="lax", path="/auth")
    return resp


def _retry_login(message: str, data: dict | None = None, status: int = 401) -> HTMLResponse:
    # Preserve only options from the signed login attempt. Never reuse a code.
    params = {}
    if data and re.fullmatch(r"[1-9][0-9]{0,9}", data.get("survey", "")):
        params["survey"] = data["survey"]
    if data and data.get("remember") is True:
        params["remember"] = "true"
    target = "/auth/google/login" + ("?" + urlencode(params) if params else "")
    resp = HTMLResponse(
        '<!doctype html><html lang="ko"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>로그인 다시 시도 · ClassBridge</title></head><body><main>'
        '<h1>Google 로그인을 완료하지 못했습니다</h1>'
        f'<p>{escape(message)}</p>'
        f'<p><a href="{escape(target, quote=True)}">Google 로그인 다시 시작</a></p>'
        '<p><a href="/">ClassBridge 홈으로</a></p></main></body></html>',
        status_code=status, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )
    if data is not None:  # Do not delete a newer request's cookie on state mismatch.
        resp.delete_cookie(OAUTH_COOKIE, path="/auth")
    return resp


@router.get("/auth/google/callback", include_in_schema=False)
async def google_callback(request: Request, code: str = "", state: str = "", db: Session = Depends(get_db)):
    request.app.state.auth_limiter.hit(address_key(request, "google-callback"))
    s = request.app.state.settings
    if enabled():
        info, passive, survey = await broker.finish(request)
        back = '/?ds=checked' + (f'#/surveys/take/{survey}' if survey else '')
        if not info or (passive and not users_repo.get_by_sub(db, info['sub'])):
            return RedirectResponse(back,303)
        from functools import partial

        from anyio import from_thread
        from starlette.concurrency import run_in_threadpool
        def register():
            ident = VerifiedIdentity(sub=info['sub'], email=info['email'], email_verified=True, name=info['name'])
            user = user_service.login_or_register(db, s, ident, commit=False)
            raw, _ = create_session(db,user,info['ttl']/3600)
            from_thread.run(partial(broker.call,'bind',local=digest(raw),sid=info['sid']))
            db.commit()
            return raw
        raw = await run_in_threadpool(register)
        target = f'/#/surveys/take/{survey}' if survey else '/'
        resp = HTMLResponse('<!doctype html><meta charset=utf-8>'
                            '<meta http-equiv="refresh" content="0;url='+target+'">'
                            '<a href="'+target+'">ClassBridge로 이동</a>')
        resp.set_cookie(SESSION_COOKIE,raw,max_age=info['ttl'],secure=True,httponly=True,samesite='lax',path='/')
        return resp
    try:
        data = _signer(request).loads(request.cookies.get(OAUTH_COOKIE, ""), max_age=600)
    except BadSignature:
        return _retry_login("로그인 요청이 만료되었습니다. 다시 시작해 주세요.")
    if not state.isascii() or not secrets.compare_digest(state, data.get("state", "")):
        return _retry_login("로그인 요청을 확인할 수 없습니다. 가장 최근에 연 탭에서 다시 시도해 주세요.")
    if not code:
        return _retry_login("계정 선택이 완료되지 않았습니다. 아래에서 다시 시작할 수 있습니다.", data)
    verifier = request.app.state.identity_verifier
    try:
        ident = verifier(s, code, data["nonce"])
    except google_oauth.ProviderUnavailable:
        return _retry_login("Google에 연결할 수 없습니다. 잠시 후 다시 시작해 주세요.", data, 503)
    except Unauthorized:
        return _retry_login("로그인 링크가 만료되었거나 이미 사용되었을 수 있습니다. 다시 시작해 주세요.", data)
    try:
        user = user_service.login_or_register(db, s, ident)
    except (Forbidden, Conflict) as exc:
        return _retry_login(exc.message, data, exc.status_code)
    survey = data.get("survey", "")
    target = f"/#/surveys/take/{survey}" if re.fullmatch(r"[1-9][0-9]{0,9}", survey) else "/"
    # Commit the login cookies in a document before starting a fresh navigation.
    # A redirect into a service-worker-controlled root can replay the callback.
    safe_target = escape(target, quote=True)
    resp = HTMLResponse(
        '<!doctype html><html lang="ko"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta http-equiv="refresh" content="0;url={safe_target}">'
        '<title>로그인 완료 · ClassBridge</title></head><body>'
        '<h1>로그인되었습니다</h1>'
        f'<p><a href="{safe_target}">ClassBridge로 이동</a></p></body></html>',
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )
    resp.delete_cookie(OAUTH_COOKIE, path="/auth")
    _start_session(request, db, user, resp, remember=data.get("remember") is True)
    return resp


@router.post("/auth/dev/login", include_in_schema=False)
def dev_login(body: DevLoginIn, request: Request, db: Session = Depends(get_db)):
    """개발·테스트 전용. 운영 환경에서는 설정 검증 단계에서 켤 수 없다.
    역할은 요청값이 아니라 서버의 이메일 허용 목록으로만 결정된다."""
    s = request.app.state.settings
    if not s.dev_login_enabled or s.is_production:
        raise NotFound("Not Found")
    email = body.email.strip().lower()
    ident = VerifiedIdentity(sub=f"dev:{email}", email=email, email_verified=True,
                                          name=body.name or email.split("@")[0])
    user = user_service.login_or_register(db, s, ident)
    resp = JSONResponse({"ok": True})
    _start_session(request, db, user, resp, remember=body.remember)
    return resp


@router.post("/auth/logout")
async def logout(request: Request, principal: Principal = Depends(require_login), db: Session = Depends(get_db)):
    if enabled():
        await broker.call('logout', local=digest(request.cookies[SESSION_COOKIE]))
    delete_session(db, request.cookies.get(SESSION_COOKIE))
    db.commit()
    resp = JSONResponse({"ok": True})
    clear_session_cookie(resp, request.app.state.settings.cookie_secure)
    return resp


@router.get("/api/me", response_model=MeOut)
def me(request: Request, principal: Principal = Depends(require_login)):
    s = request.app.state.settings
    u = principal.user
    return MeOut(
        id=u.id, email=u.email, name=u.name, role=u.role,
        # Scope local UI choices without storing an account number or email on shared devices.
        preference_key=hmac.digest(s.secret_key.encode(), f"ui-v1:{u.id}:{u.google_sub}".encode(), "sha256").hex()[:32],
        permissions=permissions_for(u.role), csrf_token=principal.session.csrf_token,
        session_remaining_seconds=max(0, math.ceil((principal.session.expires_at - utcnow()).total_seconds())),
        features={"surveys": s.feature_surveys, "suggestions": s.feature_suggestions, "ai": s.ai_mode,
                  "public_notice": s.public_notice_enabled},
    )


@router.get("/api/auth/config")
def auth_config(request: Request):
    """로그인 화면용 공개 정보 (비밀 없음)."""
    s = request.app.state.settings
    result = {"google": bool(s.google_client_id), "dev_login": s.dev_login_enabled and not s.is_production}
    if enabled():
        result.update(google=True, dongseol=True)
    result["suggestions"] = s.feature_suggestions
    # Some browser engines attach cookies even with credentials="omit".
    # Check delivery before a writer sends any private text or receipt token.
    if request.headers.get("X-Anonymous-Check") == "1":
        result["private_suggestions_ready"] = not {
            "cb_session", "__Host-ds_class", SESSION_COOKIE}.intersection(request.cookies)
    if s.public_notice_enabled:
        result["notice"] = {"version": NOTICE_VERSION, "url": "/privacy", "support_email": s.support_email}
    return result


@router.get("/privacy", response_class=HTMLResponse, include_in_schema=False)
def privacy_notice(request: Request):
    settings = request.app.state.settings
    if not settings.public_notice_enabled:
        raise NotFound("Not Found")
    return HTMLResponse(render_notice(settings))


auth_config.public = True  # type: ignore[attr-defined]
