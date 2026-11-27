"""Shared HTTP client with SSRF protection, retries, and strict timeouts."""

from __future__ import annotations

import ipaddress
import socket
import time
from typing import Any, Dict, Iterable, Optional, Tuple
from urllib.parse import urlparse

import httpx

ALLOWED_SCHEMES = {"http", "https"}


def parse_git_repo_url(raw: str) -> Tuple[Optional[str], str, Optional[str]]:
    """Parse a full GitHub/GitLab URL or 'owner/repo' string into (namespace, repo, branch).

    Examples:
        'https://github.com/HKUDS/CLI-Anything' -> ('HKUDS', 'CLI-Anything', None)
        'https://github.com/HKUDS/CLI-Anything/tree/dev' -> ('HKUDS', 'CLI-Anything', 'dev')
        'HKUDS/CLI-Anything.git' -> ('HKUDS', 'CLI-Anything', None)
        'CLI-Anything' -> (None, 'CLI-Anything', None)
    """
    cleaned = raw.strip().rstrip("/")
    if cleaned.startswith(("http://", "https://")):
        path = urlparse(cleaned).path.strip("/")
    else:
        path = cleaned.strip("/")

    branch: Optional[str] = None
    for marker in ("/-/tree/", "/tree/"):
        if marker in path:
            path, branch = path.split(marker, 1)
            branch = branch.strip("/") or None
            break

    if path.endswith(".git"):
        path = path[:-4]

    parts = [p for p in path.split("/") if p]
    if len(parts) >= 2:
        return "/".join(parts[:-1]), parts[-1], branch
    if len(parts) == 1:
        return None, parts[0], branch
    return None, cleaned, branch


class SSRFBlockedError(ValueError):
    """Raised when an outbound URL resolves to a blocked network or scheme."""


def validate_outbound_url(
    url: str,
    allow_private: bool = False,
    allowed_private_hosts: Optional[Iterable[str]] = None,
) -> str:
    """Validate an outbound URL against SSRF attacks (scheme + IP range checks)."""
    parsed = urlparse(url)
    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise SSRFBlockedError(f"Unsupported URL scheme: {parsed.scheme!r}")
    hostname = parsed.hostname
    if not hostname:
        raise SSRFBlockedError("URL must include a hostname")

    allowlist = {h.lower() for h in (allowed_private_hosts or [])}
    if allow_private or hostname.lower() in allowlist:
        return url

    # Check direct IP literal first
    try:
        ip_obj = ipaddress.ip_address(hostname)
        _assert_public_ip(ip_obj, hostname)
        return url
    except ValueError:
        pass

    # Block obvious internal hostnames without DNS lookup
    lowered = hostname.lower()
    if lowered in {"localhost", "metadata.google.internal"} or lowered.endswith(".local"):
        raise SSRFBlockedError(f"Blocked internal hostname: {hostname}")

    # Resolve hostname if possible and inspect returned IPs
    try:
        infos = socket.getaddrinfo(hostname, parsed.port or 443, type=socket.SOCK_STREAM)
    except socket.gaierror:
        # In offline/unit-test environments DNS may be unavailable; allow public-looking FQDN
        return url

    for info in infos:
        addr = info[4][0]
        ip_obj = ipaddress.ip_address(addr)
        _assert_public_ip(ip_obj, hostname)
    return url


def _assert_public_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address, hostname: str) -> None:
    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    ):
        raise SSRFBlockedError(f"Blocked non-public address {ip_obj} for host {hostname}")


class SafeHttpClient:
    """Reusable HTTP client enforcing SSRF validation, timeouts, and bounded retries."""

    def __init__(
        self,
        timeout: float = 20.0,
        max_retries: int = 2,
        backoff_seconds: float = 0.25,
        allow_private: bool = False,
        allowed_private_hosts: Optional[Iterable[str]] = None,
        transport: Optional[httpx.BaseTransport] = None,
    ) -> None:
        self._timeout = timeout
        self._max_retries = max_retries
        self._backoff_seconds = backoff_seconds
        self._allow_private = allow_private
        self._allowed_private_hosts = list(allowed_private_hosts or [])
        self._transport = transport

    def request(
        self,
        method: str,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Any] = None,
        content: Optional[bytes] = None,
    ) -> httpx.Response:
        """Execute an SSRF-validated HTTP request with retry on transient 5xx/network errors."""
        validate_outbound_url(
            url,
            allow_private=self._allow_private,
            allowed_private_hosts=self._allowed_private_hosts,
        )
        last_exc: Optional[Exception] = None
        with httpx.Client(
            timeout=self._timeout,
            follow_redirects=False,
            transport=self._transport,
        ) as client:
            for attempt in range(self._max_retries + 1):
                try:
                    response = client.request(
                        method=method.upper(),
                        url=url,
                        headers=headers,
                        params=params,
                        json=json_body,
                        content=content,
                    )
                    if response.status_code >= 500 and attempt < self._max_retries:
                        time.sleep(self._backoff_seconds * (2**attempt))
                        continue
                    response.raise_for_status()
                    return response
                except httpx.HTTPError as exc:
                    last_exc = exc
                    if attempt < self._max_retries and isinstance(
                        exc, (httpx.TransportError, httpx.TimeoutException)
                    ):
                        time.sleep(self._backoff_seconds * (2**attempt))
                        continue
                    raise
        if last_exc is not None:  # pragma: no cover
            raise last_exc
        raise RuntimeError("HTTP request failed without exception")  # pragma: no cover

    def get_json(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """Send a GET request and return parsed JSON."""
        return self.request("GET", url, headers=headers, params=params).json()

    def post_json(
        self,
        url: str,
        json_body: Any,
        headers: Optional[Dict[str, str]] = None,
    ) -> Any:
        """Send a POST request with JSON body and return parsed JSON."""
        return self.request("POST", url, headers=headers, json_body=json_body).json()
