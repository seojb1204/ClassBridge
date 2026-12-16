"""Synthetic guests only. Never post through a signed-in client's cookie jar."""
import hashlib
import secrets
import uuid
from datetime import date
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.models import Suggestion
from app.services import suggestion_board

HEADERS = {"X-Anonymous-Submit": "1"}
DEFAULT = {"title": "시설 문의", "pin": "039182", "is_public": False}


def submit(client, data):
    return TestClient(client.app).post("/api/suggestions/anonymous", json={**DEFAULT, **data}, headers=HEADERS)


def legacy(session, content):
    token = secrets.token_urlsafe(32)
    session.add(Suggestion(id=str(uuid.uuid4()), category="other", submitted_on=date.today(),
                           content=content, receipt_hash=hashlib.sha256(token.encode()).hexdigest(), is_public=False))
    return token


def save(db, category, content, public, now):
    body = SimpleNamespace(**{**DEFAULT, "category": category, "content": content, "is_public": public})
    return suggestion_board.create(db, body, "test-secret", now=now)


def receipt(server, content):
    from sqlalchemy.orm import Session

    from app.db import make_engine
    base, path = server
    engine = make_engine("sqlite:///" + str(path))
    try:
        with Session(engine) as db:
            token = legacy(db, content)
            db.commit()
        return base + "/static/suggest.html#receipt=" + token
    finally:
        engine.dispose()
