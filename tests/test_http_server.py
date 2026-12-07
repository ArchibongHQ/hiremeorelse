# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 4 MCP Server + Heartbeat. AGPL-3.0.
"""Streamable HTTP transport tests: local ephemeral port, same tools
as stdio, plus the no-SSE / no-session properties and the remote-bind
auth guard."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers_p4 import make_store, seed_application, seed_lead, seed_tracker  # noqa: E402
from mcp_server import http_server  # noqa: E402
from mcp_server.http_server import HttpTransportError, make_server  # noqa: E402
from mcp_server.tools import ToolContext  # noqa: E402


def seed_one(conn):
    seed_lead(conn, "lead-1", "Python Developer", "Acme",
              apply_url="https://example.com/jobs/1")
    seed_tracker(conn, "lead-1", "Python Developer", "Acme",
                 status="Awaiting Approval", fit_total=88.0)
    seed_application(conn, "lead-1", status="Awaiting Approval")


def post(url, payload, headers=None):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **(headers or {})},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(body)
        except json.JSONDecodeError:
            return exc.code, {"raw": body}


def get(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


class TestHttpServer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        store = make_store(Path(self.tmp.name), seed=seed_one)
        self.server = make_server("127.0.0.1", 0,
                                  ctx=ToolContext(store=store))
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       kwargs={"poll_interval": 0.05},
                                       daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.tmp.cleanup()

    def test_post_tools_list(self):
        status, body = post(self.base + "/mcp",
                            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        self.assertEqual(status, 200)
        self.assertEqual(len(body["result"]["tools"]), 7)
        self.assertEqual(body["result"]["protocolVersion"], "2026-07-28")

    def test_post_tools_call_same_result_as_stdio(self):
        status, body = post(
            self.base + "/",
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "get_tracker_summary", "arguments": {}}},
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            body["result"]["structuredContent"]["total_tracked"], 1)

    def test_post_unknown_path_404(self):
        status, body = post(self.base + "/nope",
                            {"jsonrpc": "2.0", "id": 1, "method": "ping"})
        self.assertEqual(status, 404)

    def test_post_malformed_json_400(self):
        req = urllib.request.Request(
            self.base + "/", data=b"{not json",
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            urllib.request.urlopen(req, timeout=10)
            self.fail("expected HTTPError")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 400)

    def test_notification_returns_202_no_body(self):
        req = urllib.request.Request(
            self.base + "/",
            data=json.dumps({"jsonrpc": "2.0", "method": "ping"}).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            self.assertEqual(resp.status, 202)
            self.assertEqual(resp.read(), b"")

    def test_mcp_session_id_rejected_not_honoured(self):
        status, body = post(
            self.base + "/mcp",
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={"Mcp-Session-Id": "abc-123"},
        )
        self.assertEqual(status, 400)
        self.assertIn("Mcp-Session-Id", body["error"]["message"])
        self.assertIn("no sessions", body["error"]["message"])

    def test_get_rejected_no_sse(self):
        status, _ = get(self.base + "/mcp",
                        headers={"Accept": "text/event-stream"})
        self.assertEqual(status, 405)
        status, _ = get(self.base + "/")
        self.assertEqual(status, 405)

    def test_post_sse_accept_rejected(self):
        # Review fix (7 Dec 2026): a POST carrying Accept: text/event-stream
        # is rejected, not just GET.
        status, _ = post(
            self.base + "/mcp",
            {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers={"Accept": "text/event-stream"},
        )
        self.assertEqual(status, 405)

    def test_post_oversize_body_rejected(self):
        # Review fix (7 Dec 2026): a huge Content-Length is refused with
        # 413 instead of allocating unbounded memory.
        req = urllib.request.Request(
            self.base + "/mcp", data=b"{}",
            headers={"Content-Type": "application/json",
                     "Content-Length": str(2 * 1024 * 1024)},
            method="POST")
        try:
            urllib.request.urlopen(req, timeout=10)
            self.fail("expected HTTPError")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 413)

    def test_post_bad_content_length_400(self):
        req = urllib.request.Request(
            self.base + "/mcp", data=b"{}",
            headers={"Content-Type": "application/json",
                     "Content-Length": "not-a-number"},
            method="POST")
        try:
            urllib.request.urlopen(req, timeout=10)
            self.fail("expected HTTPError")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 400)

    def test_initialize_rejected_over_http(self):
        status, body = post(
            self.base + "/mcp",
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2026-07-28"}},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["error"]["code"], -32601)


class TestRemoteBindGuard(unittest.TestCase):
    def test_remote_bind_without_token_refused(self):
        with self.assertRaises(HttpTransportError):
            make_server("0.0.0.0", 0, token=None)

    def test_remote_bind_with_token_allowed(self):
        server = make_server("0.0.0.0", 0, token="secret-token")
        try:
            self.assertIsNotNone(server.server_address)
        finally:
            server.server_close()

    def test_token_required_when_configured(self):
        server = make_server("127.0.0.1", 0, token="secret-token")
        thread = threading.Thread(target=server.serve_forever,
                                  kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            status, _ = post(base + "/mcp",
                             {"jsonrpc": "2.0", "id": 1, "method": "ping"})
            self.assertEqual(status, 401)
            status, body = post(
                base + "/mcp",
                {"jsonrpc": "2.0", "id": 1, "method": "ping"},
                headers={"Authorization": "Bearer secret-token"},
            )
            self.assertEqual(status, 200)
            self.assertEqual(body["result"], {})
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_wrong_token_refused_on_localhost(self):
        # A wrong Bearer token is 401, not a silent pass-through.
        server = make_server("127.0.0.1", 0, token="secret-token")
        thread = threading.Thread(target=server.serve_forever,
                                  kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            status, _ = post(base + "/mcp",
                             {"jsonrpc": "2.0", "id": 1, "method": "ping"},
                             headers={"Authorization": "Bearer wrong-token"})
            self.assertEqual(status, 401)
            status, _ = post(base + "/mcp",
                             {"jsonrpc": "2.0", "id": 1, "method": "ping"},
                             headers={"Authorization": "Basic secret-token"})
            self.assertEqual(status, 401)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_blank_token_means_open(self):
        # An empty token is the same as no token (local_auth rule).
        server = make_server("127.0.0.1", 0, token="")
        thread = threading.Thread(target=server.serve_forever,
                                  kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            status, body = post(base + "/mcp",
                                {"jsonrpc": "2.0", "id": 1, "method": "ping"})
            self.assertEqual(status, 200)
            self.assertEqual(body["result"], {})
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


class TestMainTokenEnv(unittest.TestCase):
    def test_main_reads_shared_token_env(self):
        # --token defaults to HIREMEORELSE_MCP_TOKEN, then the shared
        # HIREMEORELSE_LOCAL_TOKEN; serve() is stubbed, never started.
        env = {"HIREMEORELSE_LOCAL_TOKEN": "shared-token"}
        with mock.patch.dict(os.environ, env, clear=False):
            os.environ.pop("HIREMEORELSE_MCP_TOKEN", None)
            with mock.patch.object(http_server, "serve") as serve:
                self.assertEqual(
                    http_server.main(["--host", "127.0.0.1",
                                      "--port", "8765"]), 0)
                self.assertEqual(serve.call_args.kwargs["token"],
                                 "shared-token")

    def test_main_mcp_token_wins_over_shared(self):
        env = {"HIREMEORELSE_MCP_TOKEN": "mcp-token",
               "HIREMEORELSE_LOCAL_TOKEN": "shared-token"}
        with mock.patch.dict(os.environ, env, clear=False):
            with mock.patch.object(http_server, "serve") as serve:
                self.assertEqual(
                    http_server.main(["--host", "127.0.0.1",
                                      "--port", "8765"]), 0)
                self.assertEqual(serve.call_args.kwargs["token"], "mcp-token")

    def test_main_no_token_env_is_open(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("HIREMEORELSE_MCP_TOKEN", None)
            os.environ.pop("HIREMEORELSE_LOCAL_TOKEN", None)
            with mock.patch.object(http_server, "serve") as serve:
                self.assertEqual(
                    http_server.main(["--host", "127.0.0.1",
                                      "--port", "8765"]), 0)
                self.assertIsNone(serve.call_args.kwargs["token"])


if __name__ == "__main__":
    unittest.main()
