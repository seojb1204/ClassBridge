"""Google OpenID Connect 로그인 (Authorization Code 흐름).

ID 토큰 서명·aud·iss·exp 검증은 검증된 라이브러리(google-auth)에 맡긴다.
"""
from __future__ import annotations

import logging
from typing import Protocol
from urllib.parse import urlencode

import httpx

from app.config import Settings
from app.core.errors import Unauthorized
from app.core.identity import VerifiedIdentity

AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
log = logging.getLogger("classbridge.oauth")
VALID_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}


def redirect_uri(settings: Settings) -> str:
    return f"{settings.base_url}/auth/google/callback"


def build_auth_url(settings: Settings, state: str, nonce: str) -> str:
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": redirect_uri(settings),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "prompt": "select_account",
    }
    return f"{AUTH_ENDPOINT}?{urlencode(params)}"


class IdentityVerifier(Protocol):
    def __call__(self, settings: Settings, code: str, nonce: str) -> VerifiedIdentity: ...


class ProviderUnavailable(Exception):
    """The provider did not respond. Do not retry a one-use code automatically."""


def verify_with_google(settings: Settings, code: str, nonce: str) -> VerifiedIdentity:
    from google.auth.exceptions import GoogleAuthError, TransportError
    from google.auth.transport import requests as g_requests
    from google.oauth2 import id_token

    try:
        resp = httpx.post(TOKEN_ENDPOINT, data={
            "code": code,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "redirect_uri": redirect_uri(settings),
            "grant_type": "authorization_code",
        }, timeout=10)
    except httpx.RequestError:
        raise ProviderUnavailable from None
    if resp.status_code >= 500 or resp.status_code == 429:
        raise ProviderUnavailable
    if resp.status_code != 200:
        try:
            error = resp.json().get("error")
        except (ValueError, AttributeError):
            error = None
        # Only a fixed code and status: no response body, credentials or user data.
        allowed = {"invalid_grant", "invalid_client", "redirect_uri_mismatch", "invalid_request"}
        category = error if isinstance(error, str) and error in allowed else "other"
        log.warning("google_token_exchange_failed status=%s category=%s", resp.status_code, category)
        raise Unauthorized("Google 인증 코드 교환에 실패했습니다")
    try:
        raw = resp.json().get("id_token")
    except (AttributeError, ValueError):
        raise Unauthorized("ID 토큰 응답을 확인할 수 없습니다") from None
    if not isinstance(raw, str) or not raw:
        raise Unauthorized("ID 토큰이 없습니다")
    try:
        claims = id_token.verify_oauth2_token(raw, g_requests.Request(), settings.google_client_id)
    except TransportError:
        raise ProviderUnavailable from None
    except (GoogleAuthError, ValueError):
        raise Unauthorized("ID 토큰 검증 실패") from None
    if not isinstance(claims, dict) or not claims.get("sub") or not claims.get("email"):
        raise Unauthorized("계정 정보를 확인할 수 없습니다")
    if claims.get("iss") not in VALID_ISSUERS:
        raise Unauthorized("발급자가 올바르지 않습니다")
    if claims.get("nonce") != nonce:
        raise Unauthorized("nonce 불일치")
    return VerifiedIdentity(
        sub=str(claims["sub"]),
        email=str(claims.get("email", "")),
        email_verified=claims.get("email_verified") is True,
        name=str(claims.get("name", "")),
    )
