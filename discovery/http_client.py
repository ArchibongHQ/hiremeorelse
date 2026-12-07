"""Minimal stdlib HTTP client for adapters (urllib, no third-party deps).

Rules, from the live probes in sources-table.md:
- Always send a real browser-style User-Agent. Ashby 403s the default
  Python-urllib UA; Workday's first attempt without a browser UA failed.
- Honour 429 (back off) and 5xx (retry a small number of times).
- Timeouts on every request; never hang the scheduler.
- No credentials are ever sent: Tier A/B sources need no auth. The only
  keyed source (JSearch) reads its key from the environment at call time
  and never stores it — see discovery/jsearch.py.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from urllib.parse import urlparse

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 "
    "HireMeOrElse-discovery/1.0"
)
DEFAULT_TIMEOUT = 30
MAX_RETRIES = 3
RETRY_BACKOFF_SECONDS = (1.0, 2.0, 4.0)
# Largest response body accepted (review fix, 7 Dec 2026): without a cap
# a hostile feed can OOM the scheduler with one huge body.
MAX_RESPONSE_BYTES = 10_485_760


class FetchError(Exception):
    """A fetch failed (network error, HTTP error, bad payload)."""


class RateLimited(FetchError):
    """HTTP 429 — the source asked us to slow down."""


class NotFound(FetchError):
    """HTTP 404 — e.g. an unknown Ashby board slug."""


# -- SSRF guards (review fix, 7 Dec 2026) --------------------------------------
# Job postings and board records are untrusted input. Two rules apply to
# every outbound fetch in this package:
# 1. A board field (slug, tenant, shard, site, company) may only contain
#    the characters a real ATS identifier has. A "/", "?", "#" or "." in
#    a subdomain-position field breaks out of the intended host entirely,
#    so anything outside the allowlist is refused before a URL is built.
#    Dots are the one exception, and only in path-segment fields: a real
#    Ashby board slug is a dotted name (kraken.com, mistral.ai) used as a
#    URL path segment, where a dot cannot break out of the host — see
#    validate_board_field(allow_dot=True). Dots stay rejected in every
#    subdomain-position field (Breezy, Personio, Recruitee, Workday
#    tenant/shard), where a dot would add a label to the host.
# 2. A caller/posting-supplied URL is fetched only when it is http(s),
#    has no userinfo, no IP-literal or localhost host, and no non-standard
#    port. Redirects are checked hop by hop for the same rules, so a
#    redirect cannot smuggle the request to a private address either.
# These guards deliberately do NOT restrict the host to ATS domains: a
# live-check of a company career-page URL is legitimate. The stricter
# ATS-host allowlist lives in approval/submission.py and applies only to
# actually submitting an application.

_BOARD_FIELD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
# Path-segment fields (Ashby slugs): same alphabet plus internal dots.
# Each dot-separated label starts with an alphanumeric, so "..", a leading
# dot and a trailing dot are all refused; length is checked separately.
_BOARD_FIELD_DOTTED_RE = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9_-]*(\.[A-Za-z0-9][A-Za-z0-9_-]*)*$"
)
_IPV4_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def validate_board_field(value, field: str = "slug",
                         allow_dot: bool = False) -> str:
    """Return ``value`` if it is a safe ATS board field, else raise FetchError.

    Accepts letters, digits, ``-`` and ``_`` only, 1-64 chars, starting
    with an alphanumeric. Rejects ``/``, ``?``, ``#``, ``.`` and friends,
    which would break out of the intended host when interpolated into a URL.

    ``allow_dot=True`` is for path-segment fields only (Ashby slugs): a
    real Ashby board slug can be a dotted name (kraken.com, mistral.ai,
    proven live 7 Dec 2026 — kraken.com returned 46 jobs) used as a URL
    path segment, where a dot cannot break out of the host. Dotted values
    still may not start or end with a dot, contain two dots in a row, or
    exceed 64 chars. Dots stay rejected everywhere else, in particular
    in subdomain-position fields (Breezy, Personio, Recruitee), where a
    dot would add a label to the host.
    """
    if not isinstance(value, str) or not 1 <= len(value) <= 64:
        raise FetchError(
            f"invalid board field {field!r}: {value!r} — expected 1-64 "
            "letters, digits, '-' or '_'"
        )
    pattern = _BOARD_FIELD_DOTTED_RE if allow_dot else _BOARD_FIELD_RE
    if not pattern.fullmatch(value):
        expected = ("letters, digits, '-' or '_', with dots allowed only "
                    "between labels" if allow_dot else
                    "letters, digits, '-' or '_'")
        raise FetchError(
            f"invalid board field {field!r}: {value!r} — expected 1-64 "
            f"{expected}"
        )
    return value


def assert_safe_fetch_url(url: str) -> str:
    """Raise FetchError unless ``url`` is safe to fetch. Returns the URL."""
    if not url or not isinstance(url, str):
        raise FetchError("cannot fetch an empty URL")
    try:
        parsed = urlparse(url)
    except ValueError as exc:
        raise FetchError(f"unparseable URL: {exc}") from exc
    if parsed.scheme not in ("http", "https"):
        raise FetchError(
            f"only http(s) URLs may be fetched, got {parsed.scheme!r}")
    if parsed.username or parsed.password:
        raise FetchError("URL must not contain credentials")
    host = (parsed.hostname or "").lower()
    if not host:
        raise FetchError("URL has no host")
    if host in ("localhost",) or host.endswith(".local"):
        raise FetchError("localhost URLs are not fetched")
    if _IPV4_RE.fullmatch(host) or ":" in host:
        raise FetchError("IP-literal URLs are not fetched")
    if parsed.port is not None and parsed.port not in (80, 443):
        raise FetchError(f"non-standard port {parsed.port} on URL")
    return url


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Redirect handler that re-applies the fetch guard on every hop."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        assert_safe_fetch_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def build_opener() -> urllib.request.OpenerDirector:
    """Opener that validates redirect targets the same way as the first URL."""
    return urllib.request.build_opener(_SafeRedirectHandler())


def _request(url: str, headers: dict | None = None,
             data: bytes | None = None, method: str = "GET") -> bytes:
    assert_safe_fetch_url(url)
    merged = {"User-Agent": DEFAULT_USER_AGENT}
    if headers:
        merged.update(headers)
    req = urllib.request.Request(url, data=data, headers=merged, method=method)
    last_error: Exception | None = None
    for attempt in range(MAX_RETRIES):
        try:
            with build_opener().open(req, timeout=DEFAULT_TIMEOUT) as resp:
                body = resp.read(MAX_RESPONSE_BYTES + 1)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise FetchError(
                        f"response from {url} over "
                        f"{MAX_RESPONSE_BYTES} bytes")
                return body
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise NotFound(f"404 fetching {url}") from exc
            if exc.code == 429:
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                wait = float(retry_after) if retry_after else RETRY_BACKOFF_SECONDS[attempt]
                if attempt < MAX_RETRIES - 1:
                    time.sleep(wait)
                    continue
                raise RateLimited(f"429 fetching {url} after {MAX_RETRIES} attempts") from exc
            if 500 <= exc.code < 600 and attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_BACKOFF_SECONDS[attempt])
                continue
            raise FetchError(f"HTTP {exc.code} fetching {url}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = exc
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_BACKOFF_SECONDS[attempt])
                continue
    raise FetchError(f"failed fetching {url}: {last_error}")


def get_bytes(url: str, headers: dict | None = None) -> bytes:
    """GET a URL, return raw bytes. Signature matches the injectable fetcher."""
    return _request(url, headers=headers, method="GET")


def get_text(url: str, headers: dict | None = None) -> str:
    """GET a URL, decode as UTF-8 (replacing undecodable bytes)."""
    return get_bytes(url, headers=headers).decode("utf-8", errors="replace")


def get_json(url: str, headers: dict | None = None):
    """GET a URL and parse the body as JSON."""
    try:
        return json.loads(get_text(url, headers=headers))
    except json.JSONDecodeError as exc:
        raise FetchError(f"invalid JSON from {url}: {exc}") from exc


def post_json(url: str, payload: dict, headers: dict | None = None):
    """POST a JSON body, parse the JSON response (Workday's cxs API)."""
    merged = {"Content-Type": "application/json", "Accept": "application/json"}
    if headers:
        merged.update(headers)
    body = json.dumps(payload).encode("utf-8")
    try:
        return json.loads(
            _request(url, headers=merged, data=body, method="POST").decode("utf-8")
        )
    except json.JSONDecodeError as exc:
        raise FetchError(f"invalid JSON from {url}: {exc}") from exc


def http_get(url: str, headers: dict | None = None, data: bytes | None = None,
             method: str = "GET") -> bytes:
    """Single injectable entry point used as the default ``http_get``.

    Adapters call ``http_get(url)`` for GET and ``http_get(url, data=...,
    method="POST")`` for POST. Tests pass a stub with the same signature.
    """
    if method == "POST":
        return _request(url, headers=headers, data=data, method="POST")
    return _request(url, headers=headers, method="GET")
