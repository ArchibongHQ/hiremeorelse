# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 4 MCP Server + Heartbeat. AGPL-3.0.
"""Stdio transport tests: spawn the real server as a subprocess with
piped stdin/stdout and drive it with JSON-RPC lines.

Covers: tools/list (7 tools), tools/call for every tool, validation
errors, unknown tool/method, malformed JSON, the initialize rejection
(2026-07-28: no handshake), notifications (no response), and empty
tracker honesty against a missing database.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers_p4 import (  # noqa: E402
    LONG_DESCRIPTION,
    make_store,
    seed_application,
    seed_lead,
    seed_tracker,
)
from mcp_server.tools import ToolContext  # noqa: E402

P4_ROOT = Path(__file__).resolve().parent.parent


def seed_one_pending(conn):
    seed_lead(conn, "lead-1", "Python Developer", "Acme",
              apply_url="https://example.com/jobs/1")
    seed_tracker(conn, "lead-1", "Python Developer", "Acme",
                 status="Awaiting Approval", fit_total=88.0)
    seed_application(conn, "lead-1", status="Awaiting Approval")


def run_server(requests, db_path: Path | None = None):
    """Spawn the stdio server, feed it request lines, return responses."""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(P4_ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    if db_path is not None:
        env["HIREMEORELSE_DB"] = str(db_path)
    proc = subprocess.Popen(
        [sys.executable, "-m", "mcp_server.mcp_server"],
        cwd=str(P4_ROOT),
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    payload = "".join(
        (r if isinstance(r, str) else json.dumps(r)) + "\n" for r in requests
    )
    stdout, stderr = proc.communicate(payload, timeout=60)
    assert proc.returncode == 0, f"server exited {proc.returncode}: {stderr}"
    return [json.loads(line) for line in stdout.splitlines() if line.strip()]


GOOD_JOB = {
    "title": "Python Developer",
    "company": "Acme",
    "description": LONG_DESCRIPTION,
    "location": "Remote",
    "work_mode": "remote",
    "url": "https://boards.greenhouse.io/acme/jobs/101",
    "posted_at": date.today().isoformat(),
    "source": "greenhouse",
}


class TestStdioServer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = make_store(Path(self.tmp.name), seed=seed_one_pending)
        self.db_path = self.store.path()

    def tearDown(self):
        self.tmp.cleanup()

    def test_tools_list_has_seven_tools(self):
        responses = run_server(
            [{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}],
            db_path=self.db_path,
        )
        self.assertEqual(len(responses), 1)
        result = responses[0]["result"]
        self.assertEqual(result["protocolVersion"], "2026-07-28")
        names = [t["name"] for t in result["tools"]]
        self.assertEqual(names, [
            "score_job_fit", "evaluate_lead_quality", "extract_lead_intel",
            "send_heartbeat", "get_pending_approvals", "get_tracker_summary",
            "ats_fetch",
        ])
        for tool in result["tools"]:
            self.assertIn("inputSchema", tool)
            self.assertIn("description", tool)

    def test_ping(self):
        responses = run_server(
            [{"jsonrpc": "2.0", "id": 1, "method": "ping"}],
            db_path=self.db_path,
        )
        self.assertEqual(responses[0]["result"], {})

    def test_all_tools_callable_over_stdio(self):
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": "score_job_fit",
                        "arguments": {"job": GOOD_JOB,
                                      "profile": {"skills": ["python"]}}}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "evaluate_lead_quality",
                        "arguments": {"job": GOOD_JOB}}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "extract_lead_intel",
                        "arguments": {"job": GOOD_JOB}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "send_heartbeat",
                        "arguments": {"dry_run": True}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
             "params": {"name": "get_pending_approvals", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 6, "method": "tools/call",
             "params": {"name": "get_tracker_summary", "arguments": {}}},
            # ats_fetch with an unknown source: validation error, not a crash.
            {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
             "params": {"name": "ats_fetch",
                        "arguments": {"source": "linkedin",
                                      "board": {"slug": "x"}}}},
        ]
        responses = run_server(requests, db_path=self.db_path)
        self.assertEqual(len(responses), 7)
        by_id = {r["id"]: r for r in responses}
        for rid in range(1, 7):
            self.assertNotIn("error", by_id[rid], by_id[rid])
            self.assertIn("structuredContent", by_id[rid]["result"])
        self.assertEqual(by_id[1]["result"]["structuredContent"]["total"] >= 0, True)
        self.assertTrue(by_id[2]["result"]["structuredContent"]["passed"])
        self.assertEqual(
            by_id[5]["result"]["structuredContent"]["count"], 1)
        self.assertEqual(
            by_id[6]["result"]["structuredContent"]["total_tracked"], 1)
        # send_heartbeat dry_run: built, not sent.
        heartbeat = by_id[4]["result"]["structuredContent"]
        self.assertFalse(heartbeat["sent"])
        self.assertTrue(heartbeat["dry_run"])
        self.assertIn("email_text", heartbeat)
        # ats_fetch linkedin: -32602, no traceback.
        self.assertEqual(by_id[7]["error"]["code"], -32602)
        self.assertNotIn("Traceback", by_id[7]["error"]["message"])

    def test_initialize_is_rejected_not_honoured(self):
        responses = run_server(
            [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"protocolVersion": "2026-07-28"}}],
            db_path=self.db_path,
        )
        self.assertEqual(responses[0]["error"]["code"], -32601)
        self.assertIn("initialize", responses[0]["error"]["message"])

    def test_unknown_method_and_tool(self):
        responses = run_server(
            [
                {"jsonrpc": "2.0", "id": 1, "method": "resources/list"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                 "params": {"name": "nope", "arguments": {}}},
            ],
            db_path=self.db_path,
        )
        self.assertEqual(responses[0]["error"]["code"], -32601)
        self.assertEqual(responses[1]["error"]["code"], -32601)

    def test_malformed_json_and_invalid_request(self):
        responses = run_server(
            ["this is not json",
             {"jsonrpc": "1.0", "id": 9, "method": "ping"},
             {"jsonrpc": "2.0", "id": 10}],  # missing method
            db_path=self.db_path,
        )
        self.assertEqual(len(responses), 3)
        self.assertEqual(responses[0]["error"]["code"], -32700)
        self.assertEqual(responses[1]["error"]["code"], -32600)
        self.assertEqual(responses[2]["error"]["code"], -32600)

    def test_notification_gets_no_response(self):
        responses = run_server(
            [
                {"jsonrpc": "2.0", "method": "ping"},  # no id: notification
                {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            ],
            db_path=self.db_path,
        )
        self.assertEqual(len(responses), 1)
        self.assertEqual(responses[0]["id"], 1)

    def test_empty_tracker_over_stdio(self):
        missing = Path(self.tmp.name) / "no-such.db"
        responses = run_server(
            [
                {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                 "params": {"name": "get_tracker_summary", "arguments": {}}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                 "params": {"name": "get_pending_approvals", "arguments": {}}},
            ],
            db_path=missing,
        )
        self.assertEqual(
            responses[0]["result"]["structuredContent"]["total_tracked"], 0)
        self.assertEqual(
            responses[1]["result"]["structuredContent"]["count"], 0)


if __name__ == "__main__":
    unittest.main()
