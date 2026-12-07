# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 4 MCP Server + Heartbeat. AGPL-3.0.
"""Streamable HTTP transport for the MCP server (PRD §11, D12).

Stdlib :mod:`http.server` only. Single POST endpoint (``/`` and
``/mcp``), JSON-RPC over HTTP, the same 7 tools and the same
validation as the stdio server — the handler delegates to
:func:`mcp_server.mcp_server.handle_request`, so the two transports
cannot drift apart.

Protocol pinned to 2026-07-28 semantics:

- NO SSE: a GET request, or any request asking for
  ``text/event-stream``, is rejected (405, no stream is ever opened).
- NO sessions: a request carrying an ``Mcp-Session-Id`` header is
  rejected (400). The header is never honoured, never echoed.
- NO ``initialize`` handshake: handled by the dispatcher as
  ``-32601`` like any unknown method.
- One JSON-RPC message per POST; the response is one JSON object.

This is a minimal stdio-equivalent transport for remote agents, NOT
a production web server: it binds localhost (127.0.0.1) by default.
Remote binding requires explicit configuration AND an auth token:

- ``HIREMEORELSE_MCP_HOST`` — set to a non-loopback host only
  deliberately; the server refuses to start remotely without a token.
- ``HIREMEORELSE_MCP_TOKEN`` — when set, clients must send
  ``Authorization: Bearer <token>``; when binding remotely without
  this token set, :func:`serve` raises instead of opening a port.
  The shared ``HIREMEORELSE_LOCAL_TOKEN`` works the same way.
  Binding localhost never requires a token to start — but when one
  IS configured, it is enforced on localhost too: an unauthenticated
  local caller gets 401, exactly like a remote one. Without a token
  the transport stays open, as before. Comparison is constant-time
  (see :mod:`hiremeorelse.local_auth`).

Run:
    python3 -m mcp_server.http_server [--host 127.0.0.1] [--port 8766]
"""

from __future__ import annotations

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# Largest MCP request body accepted (review fix, 7 Dec 2026): without a
# cap a huge Content-Length allocates unbounded memory in the handler.
MAX_BODY_BYTES = 1_048_576

# Same path bootstrap as mcp_server.py.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp_server.mcp_server import handle_request  # noqa: E402
from mcp_server.tools import ToolContext  # noqa: E402
from hiremeorelse.local_auth import (  # noqa: E402
    ENV_LOCAL_TOKEN,
    is_authorized,
    resolve_token,
)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8766
# NOTE: the Python sidecar already listens on 8765 — the MCP server
# defaults to 8766 so the two never collide (review fix, 7 Dec 2026).

ENV_HOST = "HIREMEORELSE_MCP_HOST"
ENV_PORT = "HIREMEORELSE_MCP_PORT"
ENV_TOKEN = "HIREMEORELSE_MCP_TOKEN"

_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}


class HttpTransportError(RuntimeError):
    """The HTTP transport refuses to start (unsafe remote binding)."""


def _is_loopback(host: str) -> bool:
    return host in _LOOPBACK_HOSTS


def _require_token_if_remote(host: str, token: str | None) -> None:
    """Refuse a remote bind without an auth token. Localhost is fine."""
    if not _is_loopback(host) and not token:
        raise HttpTransportError(
            "refusing to bind a non-loopback host without an auth token: "
            f"set {ENV_TOKEN} (and send Authorization: Bearer <token>), "
            "or bind 127.0.0.1"
        )


def _check_auth(handler: BaseHTTPRequestHandler, token: str | None) -> bool:
    """When a token is configured, require Bearer auth — on localhost
    as well as remotely. Returns True when the request is authorised
    (or no token is configured). Delegates to
    :mod:`hiremeorelse.local_auth`, so both transports share one
    constant-time check and one blank-counts-as-unset rule."""
    return is_authorized(handler.headers.get("Authorization"), token)


class _Handler(BaseHTTPRequestHandler):
    """One POST endpoint; everything else is rejected, never streamed."""

    server_version = "HireMeOrElseMCP/0.1.0"
    protocol_version = "HTTP/1.1"
    ctx: ToolContext = ToolContext()
    token: str | None = None

    # -- helpers ------------------------------------------------------
    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _reject(self, status: int, message: str) -> None:
        self._send_json(status, {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": message},
        })

    def log_message(self, fmt, *args):  # noqa: A003 — keep the test log clean
        pass

    # -- verbs ----------------------------------------------------------
    def do_POST(self):
        # Sessions are not honoured: reject, do not echo or store.
        if self.headers.get("Mcp-Session-Id") is not None:
            self._reject(
                400,
                "Mcp-Session-Id is not supported (protocol 2026-07-28: "
                "no sessions)",
            )
            return
        if self.path not in ("/", "/mcp"):
            self._reject(404, f"Not found: {self.path!r} (POST / or /mcp only)")
            return
        if not _check_auth(self, self.token):
            self._reject(401, "Unauthorized: Bearer token required")
            return
        if (self.headers.get("Accept") or "").startswith("text/event-stream"):
            self._reject(405, "SSE is not supported (protocol 2026-07-28)")
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self._reject(400, "Invalid Content-Length")
            return
        if length > MAX_BODY_BYTES:
            self._reject(413, f"Request body over {MAX_BODY_BYTES} bytes")
            return
        raw = self.rfile.read(length) if length else b""
        try:
            message = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._reject(400, "Parse error: request body must be a JSON object")
            return
        response = handle_request(message, self.ctx)
        if response is None:
            # Notification: no response body, 202 Accepted.
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._send_json(200, response)

    def do_GET(self):
        # No SSE, ever: a GET (the SSE handshake shape) is rejected.
        accept = self.headers.get("Accept") or ""
        if "text/event-stream" in accept or self.path in ("/", "/mcp"):
            self._reject(
                405,
                "Method Not Allowed: this transport is JSON-RPC over "
                "POST only; server-sent events (SSE) are not supported "
                "(protocol 2026-07-28)",
            )
            return
        self._reject(404, f"Not found: {self.path!r}")

    # Every other verb is rejected the same way.
    def do_PUT(self):
        self._reject(405, "Method Not Allowed: POST only")

    def do_DELETE(self):
        self._reject(405, "Method Not Allowed: POST only")

    def do_PATCH(self):
        self._reject(405, "Method Not Allowed: POST only")


def make_server(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
                token: str | None = None,
                ctx: ToolContext | None = None) -> ThreadingHTTPServer:
    """Build the HTTP server. Raises HttpTransportError on an unsafe
    remote bind (non-loopback host without a token)."""
    _require_token_if_remote(host, token)

    class BoundHandler(_Handler):
        pass

    BoundHandler.ctx = ctx or ToolContext()
    BoundHandler.token = token
    return ThreadingHTTPServer((host, port), BoundHandler)


def serve(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
          token: str | None = None,
          ctx: ToolContext | None = None) -> None:
    """Serve forever (until Ctrl-C)."""
    server = make_server(host, port, token, ctx)
    print(
        f"HireMeOrElse MCP Streamable HTTP on http://{host}:{server.server_address[1]} "
        f"(POST / or /mcp; no SSE, no sessions)"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog="http_server.py",
        description="HireMeOrElse MCP Streamable HTTP transport (POST only, no SSE, no sessions).",
    )
    parser.add_argument("--host", default=os.environ.get(ENV_HOST, DEFAULT_HOST))
    parser.add_argument("--port", type=int, default=int(os.environ.get(ENV_PORT, DEFAULT_PORT)))
    parser.add_argument("--token", default=resolve_token(
        env_names=(ENV_TOKEN, ENV_LOCAL_TOKEN)))
    args = parser.parse_args(argv)
    try:
        serve(host=args.host, port=args.port, token=args.token)
    except HttpTransportError as exc:
        print(f"http server refused to start: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
