"""Short-lived, purpose-separated IP keys; never store the address or payload."""
import hashlib
import hmac

from fastapi import Request

from app.core.client_ip import client_address


def address_key(request: Request, purpose: str) -> str:
    settings = request.app.state.settings
    address = client_address(request, settings.trusted_proxy_hops)
    return hmac.new(settings.secret_key.encode(), f"{purpose}:{address}".encode(), hashlib.sha256).hexdigest()
