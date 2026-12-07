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
import time
import urllib.error
import urllib.request

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 "
    "HireMeOrElse-discovery/1.0"
)
DEFAULT_TIMEOUT = 30
MAX_RETRIES = 3
RETRY_BACKOFF_SECONDS = (1.0, 2.0, 4.0)


class FetchError(Exception):
    """A fetch failed (network error, HTTP error, bad payload)."""


class RateLimited(FetchError):
    """HTTP 429 — the source asked us to slow down."""


class NotFound(FetchError):
    """HTTP 404 — e.g. an unknown Ashby board slug."""


def _request(url: str, headers: dict | None = None,
             data: bytes | None = None, method: str = "GET") -> bytes:
    merged = {"User-Agent": DEFAULT_USER_AGENT}
    if headers:
        merged.update(headers)
    req = urllib.request.Request(url, data=data, headers=merged, method=method)
    last_error: Exception | None = None
    for attempt in range(MAX_RETRIES):
        try:
            with urllib.request.urlopen(req, timeout=DEFAULT_TIMEOUT) as resp:
                return resp.read()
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
