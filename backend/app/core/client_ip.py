"""Resolve the client IP without trusting header values the client controls."""

import hmac
import logging
import time
from collections.abc import Sequence
from ipaddress import IPv6Address, ip_address, ip_network

from starlette.requests import Request

from app.core.config import get_settings


def resolve_client_ip(forwarded_for: Sequence[str], peer: str, hops: int) -> str:
    """Return the address the outermost of ``hops`` trusted proxies saw, else the socket peer.

    Each trusted proxy appends one entry to X-Forwarded-For, so only the last ``hops`` entries
    are trustworthy. Never returns text that is not an IP address (it is written to logs).

    Run uvicorn with --no-proxy-headers: by default it replaces the socket peer with
    X-Forwarded-For for connections from this machine, before this code sees it.
    """
    peer = _valid_ip(peer) or "unknown"
    entries = [entry.strip() for value in forwarded_for for entry in value.split(",")]
    if hops <= 0 or len(entries) < hops:
        return peer
    return _valid_ip(entries[-hops]) or peer


def throttle_network(ip: str) -> str:
    """The part of an address one customer controls: an IPv4 address, or an IPv6 /64."""
    if _valid_ip(ip) is None:
        return ip
    address = ip_address(ip)
    if not isinstance(address, IPv6Address):
        return str(address)
    if address.ipv4_mapped:
        return str(address.ipv4_mapped)
    return str(ip_network((address, 64), strict=False).network_address)


def _valid_ip(value: str) -> str | None:
    if "%" in value:  # an IPv6 scope id may hold any text
        return None
    try:
        return str(ip_address(value))
    except ValueError:
        return None


logger = logging.getLogger(__name__)
_last_mismatch_warning = [0.0]
MISMATCH_WARNING_SECONDS = 60


def _warn_of_a_mismatch() -> None:
    """Once a minute at most: if our proxy's secret stops matching (a rotation done on one side
    only), every visitor shares one throttling bucket, which must not go unnoticed."""
    now = time.monotonic()
    if now - _last_mismatch_warning[0] >= MISMATCH_WARNING_SECONDS:
        _last_mismatch_warning[0] = now
        logger.warning(
            "a request named a client address without the right proxy secret: check that "
            "PROXY_SHARED_SECRET is the same on Vercel and here (docs/DEPLOY.md)"
        )


# Set by the frontend proxy (frontend/src/middleware.ts), believed only with the shared secret.
CLIENT_IP_HEADER = "x-agently-client-ip"
PROXY_SECRET_HEADER = "x-agently-proxy-secret"  # noqa: S105 - a header name


def from_trusted_proxy(headers, secret: str | None) -> str | None:
    """The visitor's address named by our own proxy, or None.

    Only when the request carries the shared secret (compared in constant time) and exactly one
    valid address. Anyone else's copy of these headers is ignored.
    """
    if not secret:
        return None
    sent = headers.getlist(PROXY_SECRET_HEADER)
    named = headers.getlist(CLIENT_IP_HEADER)
    if len(sent) != 1 or len(named) != 1:
        return None
    if not hmac.compare_digest(sent[0].encode(), secret.encode()):
        _warn_of_a_mismatch()
        return None
    return _valid_ip(named[0].strip())


def get_client_ip(request: Request) -> str:
    settings = get_settings()
    secret = settings.proxy_shared_secret
    named = from_trusted_proxy(request.headers, secret.get_secret_value() if secret else None)
    if named is not None:
        return named
    peer = request.client.host if request.client else "unknown"
    hops = settings.trusted_proxy_hops or 0
    return resolve_client_ip(request.headers.getlist("x-forwarded-for"), peer, hops)
