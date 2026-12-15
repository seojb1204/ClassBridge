import logging

import httpx
import pytest

from app.core.errors import Unauthorized
from app.core.middleware import AnonymousAccessLogFilter
from app.infra.google_oauth import ProviderUnavailable, verify_with_google
from tests.conftest import make_settings


def test_callback_access_log_strips_query_only():
    record = logging.LogRecord('uvicorn.access', logging.INFO, '', 0, '%s %s %s %s %s',
        ('client', 'GET', '/auth/google/callback?code=secret&state=private', '1.1', 200), None)
    assert AnonymousAccessLogFilter().filter(record)
    assert record.args[2] == '/auth/google/callback'
    assert 'secret' not in record.getMessage() and 'private' not in record.getMessage()


@pytest.mark.parametrize("path", ["/api/staff/notes", "/api/admin/users", "/auth/google/login"])
def test_search_values_never_reach_access_log(path):
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, "%s %s %s %s %s",
                               ("client", "GET", path + "?q=PRIVATE&offset=2", "1.1", 200), None)
    assert AnonymousAccessLogFilter().filter(record)
    assert record.args[2] == path and "PRIVATE" not in record.getMessage()


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/auth/config"),
    ("POST", "/api/suggestions/receipt/?q=PRIVATE"),
    ("POST", "/api/suggestions/anonymous/"),
    ("POST", "/api/surveys/2/responses/?q=PRIVATE"),
    ("GET", "/api/public-surveys/private-token/"),
    ("POST", "/api/public-surveys/private-token/responses/?q=PRIVATE"),
])
def test_no_access_entry_on_anonymous_redirects(method, path):
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, "%s %s %s %s %s",
                               ("client", method, path, "1.1", 307), None)
    assert not AnonymousAccessLogFilter().filter(record)


@pytest.mark.parametrize('error,expected', [('invalid_grant', 'invalid_grant'), ('SECRET', 'other')])
def test_token_error_log_uses_fixed_categories(monkeypatch, caplog, error, expected):
    # Alembic fileConfig in earlier migration tests disables existing loggers.
    monkeypatch.setattr(logging.getLogger("classbridge.oauth"), "disabled", False)
    monkeypatch.setattr(httpx, 'post', lambda *args, **kwargs: httpx.Response(400,
        json={'error': error, 'error_description': 'PRIVATE description'}))
    with caplog.at_level(logging.WARNING), pytest.raises(Unauthorized):
        verify_with_google(make_settings('sqlite://', google_client_id='cid', google_client_secret='SECRET'),
                           'PRIVATE-code', 'PRIVATE-nonce')
    assert f'category={expected}' in caplog.text
    assert 'SECRET' not in caplog.text and 'PRIVATE' not in caplog.text


@pytest.mark.parametrize("case", ["timeout", "server", "not_json", "not_dict", "wrong_type", "certs"])
def test_exchange_failure_does_not_expose_provider_response(monkeypatch, caplog, case):
    from google.auth.exceptions import TransportError
    from google.oauth2 import id_token

    def response(*args, **kwargs):
        if case == "timeout":
            raise httpx.ReadTimeout("PRIVATE")
        if case == "server":
            return httpx.Response(503, text="PRIVATE")
        if case == "not_json":
            return httpx.Response(200, text="PRIVATE")
        if case == "not_dict":
            return httpx.Response(200, json=["PRIVATE"])
        return httpx.Response(200, json={"id_token": "PRIVATE" if case == "certs" else 1})

    def verify(*args):
        assert case == "certs"
        raise TransportError("PRIVATE")

    monkeypatch.setattr(httpx, "post", response)
    monkeypatch.setattr(id_token, "verify_oauth2_token", verify)
    expected = ProviderUnavailable if case in ("timeout", "server", "certs") else Unauthorized
    with pytest.raises(expected) as error:
        verify_with_google(make_settings("sqlite://"), "PRIVATE-code", "PRIVATE-nonce")
    assert "PRIVATE" not in caplog.text + str(error.value)
