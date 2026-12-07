# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — opt-in localhost token. AGPL-3.0.
"""Shared opt-in Bearer token for the localhost transports.

Both loopback servers — the FastAPI sidecar (``hiremeorelse.sidecar``)
and the MCP Streamable HTTP transport (``mcp_server.http_server``) —
bind 127.0.0.1 only, and by default they accept any local caller: the
desktop app is the only client and the OS user is the trust boundary.
Any other process running as the user (or another local user, on a
shared machine) can reach them too, so an opt-in token closes that
hole for users who want it:

- ``HIREMEORELSE_LOCAL_TOKEN`` — one token for both transports.
- ``HIREMEORELSE_SIDECAR_TOKEN`` — sidecar-only; wins over the shared
  one for the sidecar.
- ``HIREMEORELSE_MCP_TOKEN`` — MCP-only; wins over the shared one for
  the MCP transport (pre-existing name, kept for compatibility).

When no token is configured (the default), the transports stay open —
nothing changes for existing setups. When a token IS configured, every
request must carry ``Authorization: Bearer <token>``; anything else is
refused (HTTP 401, WebSocket close 4401) before any handler runs.

Rules, by design:
- The token comes from the environment or an explicit argument, never
  from a hardcoded value and never from a committed file. There is no
  default token: an empty or whitespace-only value is the same as
  unset, so a stray ``HIREMEORELSE_LOCAL_TOKEN=`` in a shell profile
  cannot silently lock the app out — or silently look locked.
- Comparison is constant-time (``hmac.compare_digest``): the token is
  a secret, and ``==`` would leak its length/prefix through timing.
- The token is never logged. A 401 response says only that a Bearer
  token is required; it never echoes what was presented.
"""

from __future__ import annotations

import hmac
import os

ENV_LOCAL_TOKEN = "HIREMEORELSE_LOCAL_TOKEN"
ENV_SIDECAR_TOKEN = "HIREMEORELSE_SIDECAR_TOKEN"
ENV_MCP_TOKEN = "HIREMEORELSE_MCP_TOKEN"


def resolve_token(explicit: str | None = None, *,
                  env_names: tuple[str, ...] = (ENV_LOCAL_TOKEN,)) -> str | None:
    """Return the token in force, or ``None`` when auth stays open.

    Precedence: an explicit non-blank argument wins, then the first
    non-blank environment variable in ``env_names`` order. A blank
    value (empty or whitespace-only) counts as unset at every level.
    """
    if explicit is not None and explicit.strip():
        return explicit.strip()
    for name in env_names:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def parse_bearer(authorization: str | None) -> str | None:
    """Extract the token from an ``Authorization`` header value.

    Accepts the ``Bearer`` scheme case-insensitively, with any amount
    of space after it. Anything else (missing header, another scheme,
    a bare ``Bearer`` with no token) returns ``None``.
    """
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer":
        return None
    token = token.strip()
    return token or None


def tokens_match(presented: str | None, expected: str | None) -> bool:
    """Constant-time token comparison. ``False`` when either side is missing."""
    if not presented or not expected:
        return False
    return hmac.compare_digest(presented, expected)


def is_authorized(authorization: str | None,
                  expected_token: str | None) -> bool:
    """True when the request may proceed: no token configured (open
    mode), or the ``Authorization`` header carries the configured
    token. False otherwise."""
    if not expected_token:
        return True
    return tokens_match(parse_bearer(authorization), expected_token)
