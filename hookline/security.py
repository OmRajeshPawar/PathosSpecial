"""SSRF guard for any user-supplied feed URL.

Adapted from TheGreatFilter/src/om_job_agent/security.py::validate_public_https_url
(re-implemented, not imported; the LinkedIn-specific clause from that source
is dropped here as irrelevant to this project — this file allowlists news
feed domains instead of blocking one platform).
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit


class UnsafeUrlError(ValueError):
    pass


def validate_public_https_url(url: str, *, resolve_dns: bool = False) -> str:
    """Reject anything that isn't a plain, public HTTPS URL.

    Used before ever handing a feed URL to feedparser/urllib in live mode.
    In replay mode this is not exercised (fixtures are read from disk), but
    it is still covered by tests — see tests/test_security.py.
    """
    parsed = urlsplit(url)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise UnsafeUrlError("Only absolute HTTPS feed URLs are allowed")
    if parsed.username or parsed.password:
        raise UnsafeUrlError("URLs containing embedded credentials are not allowed")

    host = parsed.hostname.lower().rstrip(".")
    if host == "localhost" or host.endswith((".localhost", ".local")):
        raise UnsafeUrlError("Local destinations are not allowed")

    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None and not address.is_global:
        raise UnsafeUrlError("Private or reserved destinations are not allowed")

    if resolve_dns:
        for result in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM):
            resolved = ipaddress.ip_address(result[4][0])
            if not resolved.is_global:
                raise UnsafeUrlError("Destination resolves to a private or reserved address")

    return url
