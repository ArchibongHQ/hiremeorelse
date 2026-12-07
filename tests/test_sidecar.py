# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — sidecar tests. AGPL-3.0.
"""Tests for hiremeorelse.sidecar (FastAPI). Skipped when FastAPI is
absent — the sidecar is an optional extra (pip install '.[sidecar]').
No live network, no live LLM, no live browser anywhere in this suite.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import fastapi  # noqa: F401
    from fastapi.testclient import TestClient
    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False

if HAS_FASTAPI:
    from helpers_p3 import make_card
    from hiremeorelse.sidecar import SidecarState, create_app


@unittest.skipUnless(HAS_FASTAPI, "FastAPI not installed (sidecar extra)")
class TestSidecar(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.state = SidecarState(
            db_path=tmp / "test.db", data_dir=tmp / "data")
        self.client = TestClient(create_app(self.state))

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_health(self) -> None:
        r = self.client.get("/api/v1/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": "ok", "schema_version": 1})

    def test_dashboard_empty(self) -> None:
        r = self.client.get("/api/v1/dashboard/summary")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["pending_approvals"], 0)
        self.assertEqual(r.json()["response_rate"], 0.0)

    def test_tracker_empty_and_patch_404(self) -> None:
        self.assertEqual(self.client.get("/api/v1/tracker").json(), [])
        r = self.client.patch("/api/v1/tracker/nope", json={"notes": "x"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()["error"]["code"], "not_found")

    def test_approvals_flow(self) -> None:
        card = make_card("lead-001")
        self.state.queue.add(card)
        self.assertEqual(len(self.client.get("/api/v1/approvals").json()), 1)
        # Batch approve refuses an unviewed diff.
        r = self.client.post("/api/v1/approvals/batch-approve",
                             json={"ids": ["lead-001"]})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "diff_not_reviewed")
        # View the diff, then approve: approved, NOT submitted.
        self.assertEqual(
            self.client.post("/api/v1/approvals/lead-001/viewed").status_code, 200)
        r = self.client.post("/api/v1/approvals/lead-001/approve")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "approved")
        self.assertFalse(r.json()["submitted"])
        self.assertIn("No live browser driver", r.json()["submission_note"])

    def test_batch_approve_after_viewed(self) -> None:
        for cid in ("a", "b"):
            self.state.queue.add(make_card(cid))
            self.client.post(f"/api/v1/approvals/{cid}/viewed")
        r = self.client.post("/api/v1/approvals/batch-approve",
                             json={"ids": ["a", "b"]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["approved"], ["a", "b"])

    def test_reject(self) -> None:
        self.state.queue.add(make_card("lead-009"))
        r = self.client.post("/api/v1/approvals/lead-009/reject",
                             json={"reason": "wrong field"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "rejected")

    def test_edit_without_latex_compiler(self) -> None:
        self.state.queue.add(make_card("lead-002"))
        r = self.client.post("/api/v1/approvals/lead-002/edit",
                             json={"latex": "\\documentclass{article}"})
        # No LaTeX compiler on this VM: honest 409, never a fake verify.
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "latex_unavailable")

    def test_edit_with_stubbed_compiler_verifies_against_profile(self) -> None:
        # Regression test: the edit endpoint once passed the card id
        # positionally to assert_text_layer (whose name is keyword-only)
        # and read result.stderr (CompileResult has .log) — both raised
        # before any verification ran, so edit always 500'd. With the
        # compiler stubbed, a good edit must return 200.
        from unittest.mock import patch

        from tailoring.compile_verify import CompileResult

        conn = self.state.connect()
        conn.execute(
            "INSERT INTO profiles (full_name, email, phone, linkedin_url,"
            " master_resume_text) VALUES (?,?,?,?,?)",
            ("Ada Lovelace", "ada@example.com", "+234 800 000 0000", "",
             "Ada Lovelace"),
        )
        conn.commit()
        conn.close()
        self.state.queue.add(make_card("lead-004"))
        fake = CompileResult(tool="pdflatex", tool_available=True,
                             success=True, pdf_path="/tmp/fake-resume.pdf",
                             log="")
        extracted = ("Ada Lovelace\nada@example.com\n+234 800 000 0000\n"
                     "Summary\nSkills\nExperience\n")
        with patch("tailoring.compile_verify.available_tools",
                   return_value={"latex": True}), \
            patch("tailoring.compile_verify.compile_latex",
                  return_value=fake), \
            patch("tailoring.compile_verify.extract_text_from_pdf",
                  return_value=extracted):
            r = self.client.post("/api/v1/approvals/lead-004/edit",
                                 json={"latex": "\\documentclass{article}"})
        self.assertEqual(r.status_code, 200, r.text)
        # The card stays pending after an edit (by design — the new diff
        # must be reviewed before approval); the materials were replaced.
        self.assertEqual(r.json()["status"], "pending")
        self.assertIn("documentclass", self.state.queue.get("lead-004").resume_latex)

    def test_edit_compile_failure_reports_log_not_500(self) -> None:
        # The compile-failed branch reads result.log (CompileResult has no
        # .stderr); a failure must be an honest 409, never a 500.
        from unittest.mock import patch

        from tailoring.compile_verify import CompileResult

        self.state.queue.add(make_card("lead-005"))
        fake = CompileResult(tool="pdflatex", tool_available=True,
                             success=False, pdf_path=None,
                             log="Emergency stop.")
        with patch("tailoring.compile_verify.available_tools",
                   return_value={"latex": True}), \
            patch("tailoring.compile_verify.compile_latex",
                  return_value=fake):
            r = self.client.post("/api/v1/approvals/lead-005/edit",
                                 json={"latex": "\\documentclass{article}"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "compile_failed")
        self.assertIn("Emergency stop", r.json()["error"]["message"])

    def test_sources_lists_tier_a(self) -> None:
        names = {s["source"] for s in self.client.get("/api/v1/sources").json()}
        self.assertIn("greenhouse", names)
        self.assertIn("lever", names)

    def test_settings_unconfigured_then_valid_then_l2_refused(self) -> None:
        got = self.client.get("/api/v1/settings").json()
        self.assertFalse(got["configured"])
        self.assertFalse(got["llm_key_present"])
        bad = self.client.patch("/api/v1/settings", json={"roles": []})
        self.assertEqual(bad.status_code, 400)
        ok = self.client.patch("/api/v1/settings", json={
            "roles": ["Software Engineer"], "locations": ["Remote"],
            "seniority": "mid",
        })
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(ok.json()["configured"])
        l2 = self.client.patch("/api/v1/settings",
                               json={"autonomy_level": "L2"})
        self.assertEqual(l2.status_code, 409)
        self.assertEqual(l2.json()["error"]["code"], "autonomy_not_proven")

    def test_settings_never_echoes_unknown_keys(self) -> None:
        # Review fix (7 Dec 2026): a stray key in the stored preferences
        # file (e.g. an api_key copied in from an example config) must
        # never be echoed back by GET /api/v1/settings.
        import json as _json

        poisoned = {
            "roles": ["Software Engineer"], "locations": ["Remote"],
            "seniority": "mid", "api_key": "sk-live-should-never-appear",
        }
        self.state.preferences_path.write_text(_json.dumps(poisoned))
        got = self.client.get("/api/v1/settings").json()
        self.assertNotIn("api_key", got)
        self.assertNotIn("sk-live-should-never-appear", _json.dumps(got))
        self.assertIn("error", got)  # invalid file: reported, not echoed

    def test_mcp_tools_seven(self) -> None:
        tools = self.client.get("/api/v1/mcp/tools").json()
        self.assertEqual(len(tools), 7)
        self.assertEqual(
            {t["name"] for t in tools},
            {"score_job_fit", "evaluate_lead_quality", "extract_lead_intel",
             "send_heartbeat", "get_pending_approvals", "get_tracker_summary",
             "ats_fetch"})

    def test_master_resume_text_ok_pdf_rejected(self) -> None:
        r = self.client.post("/api/v1/settings/master-resume",
                             files={"file": ("resume.txt", b"Python developer.")})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["stored"])
        r = self.client.post("/api/v1/settings/master-resume",
                             files={"file": ("resume.pdf", b"%PDF-1.4")})
        self.assertEqual(r.status_code, 415)

    def test_websocket_accepts_and_broadcasts_approval(self) -> None:
        self.state.queue.add(make_card("lead-003"))
        with self.client.websocket_connect("/ws/events") as ws:
            self.client.post("/api/v1/approvals/lead-003/viewed")
            self.client.post("/api/v1/approvals/lead-003/approve")
            msg = ws.receive_json()
            self.assertEqual(msg["type"], "application.awaiting_approval")
            self.assertEqual(msg["payload"]["card_id"], "lead-003")


@unittest.skipUnless(HAS_FASTAPI, "FastAPI not installed (sidecar extra)")
class TestSidecarMock(unittest.TestCase):
    def test_mock_mode_serves_fixtures_read_only(self) -> None:
        state = SidecarState(mock=True)
        client = TestClient(create_app(state))
        rows = client.get("/api/v1/tracker").json()
        self.assertIsInstance(rows, list)
        r = client.patch("/api/v1/tracker/x", json={"notes": "y"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "mock_mode")


if __name__ == "__main__":
    unittest.main()
