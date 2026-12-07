# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 4 MCP Server + Heartbeat. AGPL-3.0.
"""MCP server over stdio (PRD §11, D12).

Hand-rolled JSON-RPC 2.0 over stdin/stdout, stdlib only. Protocol
pinned to the 2026-07-28 semantics:

- NO sessions, NO ``Mcp-Session-Id``, NO ``initialize`` handshake,
  NO deprecated HTTP+SSE.
- A client that sends ``initialize`` gets ``-32601 Method not found``
  (the method does not exist in this revision) — it is not honoured,
  and the server keeps working.
- Supported methods: ``ping``, ``tools/list``, ``tools/call``.
  Anything else is ``-32601``.
- One JSON-RPC message per line on stdin; one response per line on
  stdout. Notifications (requests with no ``id``) get no response.
- Errors are JSON-RPC errors, never tracebacks: a handler that
  raises is reported as ``-32603`` with the message only.

Run:
    python3 -m mcp_server.mcp_server
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# Allow running as ``python3 -m mcp_server.mcp_server`` from the p4-mcp
# tree, or as a script from anywhere: the parent dir holds the
# ``mcp_server`` and ``heartbeat`` packages.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp_server import __version__  # noqa: E402
from mcp_server.tools import ToolContext, ToolError, call_tool, list_tools  # noqa: E402

PROTOCOL_VERSION = "2026-07-28"

SERVER_INFO = {
    "name": "hiremeorelse-mcp",
    "version": __version__,
}


def _error_response(code: int, message: str, request_id):
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }


def _result_response(result, request_id):
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def handle_request(message, ctx: ToolContext | None = None):
    """Handle one decoded JSON-RPC message. Returns a response dict,
    or None for notifications / unanswerable input.

    Pure function (no I/O) so tests can call it directly; the stdio
    loop in :func:`serve` is the only I/O.
    """
    ctx = ctx or ToolContext()
    if not isinstance(message, dict):
        return _error_response(-32600, "Invalid Request: expected a JSON object", None)
    if message.get("jsonrpc") != "2.0":
        return _error_response(-32600, "Invalid Request: jsonrpc must be '2.0'", message.get("id"))
    if "method" not in message:
        return _error_response(-32600, "Invalid Request: missing 'method'", message.get("id"))
    request_id = message.get("id")
    is_notification = "id" not in message
    method = message["method"]
    params = message.get("params") or {}

    if not isinstance(params, dict):
        if not is_notification:
            return _error_response(-32602, "Invalid params: params must be an object", request_id)
        return None

    try:
        if method == "ping":
            result = {}
        elif method == "tools/list":
            result = {
                "protocolVersion": PROTOCOL_VERSION,
                "serverInfo": SERVER_INFO,
                "tools": list_tools(),
            }
        elif method == "tools/call":
            name = params.get("name")
            if not isinstance(name, str) or not name:
                raise ToolError(-32602, "Invalid params: tools/call needs a 'name' string")
            structured = call_tool(name, params.get("arguments", {}), ctx)
            result = {
                "content": [
                    {"type": "text", "text": json.dumps(structured, indent=2)}
                ],
                "structuredContent": structured,
            }
        else:
            # Includes "initialize": the 2026-07-28 revision removed
            # the handshake, so it is not a method here. The error
            # tells the client exactly that.
            if method == "initialize":
                raise ToolError(
                    -32601,
                    "Method not found: 'initialize' is not part of the "
                    "2026-07-28 protocol (no handshake, no sessions)",
                )
            raise ToolError(-32601, f"Method not found: {method!r}")
    except ToolError as exc:
        if is_notification:
            return None
        return _error_response(exc.code, exc.message, request_id)
    except Exception as exc:  # noqa: BLE001 — never a traceback to the client
        if is_notification:
            return None
        return _error_response(-32603, f"Internal error: {exc}", request_id)

    if is_notification:
        return None
    return _result_response(result, request_id)


def handle_line(line: str, ctx: ToolContext | None = None) -> str | None:
    """Handle one raw stdin line. Returns the response line, or None
    when nothing should be written (empty line / notification)."""
    if not line.strip():
        return None
    try:
        message = json.loads(line)
    except json.JSONDecodeError:
        response = _error_response(-32700, "Parse error: not valid JSON", None)
        return json.dumps(response)
    response = handle_request(message, ctx)
    if response is None:
        return None
    return json.dumps(response)


def serve(ctx: ToolContext | None = None) -> int:
    """Read JSON-RPC lines from stdin, write responses to stdout."""
    ctx = ctx or ToolContext()
    for line in sys.stdin:
        try:
            response = handle_line(line, ctx)
        except Exception as exc:  # noqa: BLE001 — the loop must not die
            response = json.dumps(
                _error_response(-32603, f"Internal error: {exc}", None)
            )
        if response is not None:
            print(response, flush=True)
    return 0


def main() -> int:
    return serve()


if __name__ == "__main__":
    raise SystemExit(main())
