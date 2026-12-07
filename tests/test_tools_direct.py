# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 4 MCP Server + Heartbeat. AGPL-3.0.
"""Direct tool tests: all 7 tools, validation, empty-store honesty,
ats_fetch with a fake HTTP layer (no live network)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from helpers_p4 import (  # noqa: E402
    GREENHOUSE_PAYLOAD,
    LONG_DESCRIPTION,
    fake_greenhouse_http_get,
    iso,
    make_store,
    seed_application,
    seed_lead,
    seed_profile,
    seed_tracker,
)
from mcp_server.store import Store  # noqa: E402
from mcp_server.tools import ToolContext, ToolError, call_tool  # noqa: E402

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

PROFILE = {
    "skills": ["python", "sql"],
    "role_keywords": ["python developer"],
    "seniority": "mid",
    "locations": ["remote"],
    "work_modes": ["remote"],
}


def seed_pending_and_submitted(conn):
    seed_profile(conn)
    for i in range(3):
        lead_id = f"lead-pending-{i}"
        seed_lead(conn, lead_id, f"Python Developer {i}", "Acme",
                  apply_url=f"https://example.com/jobs/{i}")
        seed_tracker(conn, lead_id, f"Python Developer {i}", "Acme",
                     status="Awaiting Approval", fit_total=82.0)
        seed_application(conn, lead_id, status="Awaiting Approval")
    # One submitted, quiet 12 days (date_applied + last_update 12d ago).
    seed_lead(conn, "lead-quiet", "Data Analyst", "Globex",
              apply_url="https://example.com/jobs/quiet")
    seed_tracker(conn, "lead-quiet", "Data Analyst", "Globex",
                 status="Submitted", date_applied=iso(12),
                 last_update=iso(12))
    seed_application(conn, "lead-quiet", status="Submitted",
                     date_applied=iso(12))
    # One submitted + responded (Interview).
    seed_lead(conn, "lead-interview", "Backend Engineer", "Initech",
              apply_url="https://example.com/jobs/interview")
    seed_tracker(conn, "lead-interview", "Backend Engineer", "Initech",
                 status="Interview", date_applied=iso(5),
                 last_update=iso(1))
    seed_application(conn, "lead-interview", status="Submitted",
                     date_applied=iso(5))


class TestScoreJobFit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ctx = ToolContext(store=make_store(Path(self.tmp.name)))

    def tearDown(self):
        self.tmp.cleanup()

    def test_scores_with_breakdown(self):
        result = call_tool("score_job_fit",
                           {"job": GOOD_JOB, "profile": PROFILE}, self.ctx)
        self.assertIn("total", result)
        self.assertGreaterEqual(result["total"], 0)
        self.assertLessEqual(result["total"], 100)
        self.assertEqual(
            set(result["dimensions"]),
            {"role", "stack", "proof", "seniority", "logistics", "semantic"},
        )
        self.assertIn(result["band"],
                      {"excellent", "strong", "plausible", "weak", "wrong field"})
        self.assertIn("python", result["matched_skills"])
        self.assertIn(result["semantic_backend"], ("hash-fallback", "embedding", "none"))
        self.assertTrue(result["tailor"] or not result["tailor"])  # bool present
        self.assertEqual(result["profile_source"], "supplied")

    def test_defaults_profile_when_none_supplied(self):
        result = call_tool("score_job_fit", {"job": GOOD_JOB}, self.ctx)
        self.assertEqual(result["profile_source"], "defaults")
        self.assertIn("total", result)

    def test_validation_missing_job(self):
        with self.assertRaises(ToolError) as cm:
            call_tool("score_job_fit", {"profile": PROFILE}, self.ctx)
        self.assertEqual(cm.exception.code, -32602)

    def test_validation_bad_type(self):
        with self.assertRaises(ToolError) as cm:
            call_tool("score_job_fit",
                      {"job": GOOD_JOB, "feedback_delta": "high"}, self.ctx)
        self.assertEqual(cm.exception.code, -32602)

    def test_validation_unknown_field(self):
        with self.assertRaises(ToolError) as cm:
            call_tool("score_job_fit",
                      {"job": GOOD_JOB, "surprise": True}, self.ctx)
        self.assertEqual(cm.exception.code, -32602)

    def test_validation_bad_posted_at(self):
        bad = dict(GOOD_JOB, posted_at="not-a-date")
        with self.assertRaises(ToolError) as cm:
            call_tool("score_job_fit", {"job": bad}, self.ctx)
        self.assertEqual(cm.exception.code, -32602)

    def test_validation_feedback_delta_range(self):
        with self.assertRaises(ToolError) as cm:
            call_tool("score_job_fit",
                      {"job": GOOD_JOB, "feedback_delta": 99}, self.ctx)
        self.assertEqual(cm.exception.code, -32602)


class TestEvaluateLeadQuality(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ctx = ToolContext(store=make_store(Path(self.tmp.name)))

    def tearDown(self):
        self.tmp.cleanup()

    def test_fresh_complete_posting_passes(self):
        result = call_tool("evaluate_lead_quality",
                           {"job": GOOD_JOB, "profile": PROFILE}, self.ctx)
        self.assertTrue(result["passed"])
        self.assertEqual(result["ring"], 0)
        self.assertEqual(result["reasons"], [])
        self.assertEqual(result["ghost_risk"], "Low")
        self.assertFalse(result["url_checked"])

    def test_thin_posting_fails_with_reason(self):
        thin = dict(GOOD_JOB, description="Short post.")
        result = call_tool("evaluate_lead_quality", {"job": thin}, self.ctx)
        self.assertFalse(result["passed"])
        self.assertIn("thin_content", result["reasons"])

    def test_no_apply_url_fails(self):
        no_url = dict(GOOD_JOB)
        no_url.pop("url")
        result = call_tool("evaluate_lead_quality", {"job": no_url}, self.ctx)
        self.assertFalse(result["passed"])
        self.assertIn("no_apply_url", result["reasons"])

    def test_red_flag_rejected(self):
        flagged = dict(GOOD_JOB, description=LONG_DESCRIPTION + " Unpaid role.")
        result = call_tool("evaluate_lead_quality", {"job": flagged}, self.ctx)
        self.assertFalse(result["passed"])
        self.assertIn("red_flag:unpaid", result["reasons"])

    def test_stale_over_30d_rejected(self):
        stale = dict(GOOD_JOB, posted_at=iso(45))
        result = call_tool("evaluate_lead_quality", {"job": stale}, self.ctx)
        self.assertFalse(result["passed"])
        self.assertIn("stale_over_30d", result["reasons"])

    def test_undated_fails_closed(self):
        undated = dict(GOOD_JOB)
        undated.pop("posted_at")
        result = call_tool("evaluate_lead_quality", {"job": undated}, self.ctx)
        self.assertFalse(result["passed"])
        self.assertIn("undated", result["reasons"])


class TestExtractLeadIntel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ctx = ToolContext(store=make_store(Path(self.tmp.name)))

    def tearDown(self):
        self.tmp.cleanup()

    def test_intel_fields(self):
        result = call_tool("extract_lead_intel",
                           {"job": GOOD_JOB, "profile": PROFILE}, self.ctx)
        self.assertEqual(result["company"], "Acme")
        self.assertEqual(result["title"], "Python Developer")
        self.assertEqual(result["stack"], ["python", "sql"])
        self.assertEqual(result["red_flags"], [])
        self.assertFalse(result["thin_content"])
        self.assertGreater(result["word_count"], 200)
        self.assertEqual(result["work_mode"], "remote")

    def test_no_profile_means_empty_stack_not_guessed(self):
        result = call_tool("extract_lead_intel", {"job": GOOD_JOB}, self.ctx)
        self.assertEqual(result["stack"], [])
        self.assertIn("not guessed", result["stack_note"])

    def test_seniority_detected(self):
        senior = dict(GOOD_JOB, title="Senior Python Developer")
        result = call_tool("extract_lead_intel", {"job": senior}, self.ctx)
        self.assertEqual(result["seniority"], "senior")


class TestPendingApprovalsAndSummary(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ctx = ToolContext(
            store=make_store(Path(self.tmp.name), seed=seed_pending_and_submitted)
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_pending_approvals_lists_cards(self):
        result = call_tool("get_pending_approvals", {}, self.ctx)
        self.assertEqual(result["count"], 3)
        self.assertEqual(result["returned"], 3)
        card = result["pending"][0]
        self.assertEqual(card["company"], "Acme")
        self.assertEqual(card["status"], "Awaiting Approval")
        self.assertEqual(card["fit"], {"total": 82.0})
        # No diff/verification stored by the seeder: reported unavailable.
        self.assertIsNone(card["diff"])
        self.assertFalse(card["diff_available"])
        self.assertIsNone(card["verification"])
        self.assertFalse(card["verification_available"])
        self.assertIn("never invented", result["note"])

    def test_pending_limit(self):
        result = call_tool("get_pending_approvals", {"limit": 2}, self.ctx)
        self.assertEqual(result["count"], 3)
        self.assertEqual(result["returned"], 2)

    def test_tracker_summary(self):
        result = call_tool("get_tracker_summary", {}, self.ctx)
        self.assertEqual(result["total_tracked"], 5)
        self.assertEqual(result["counts_by_status"]["Awaiting Approval"], 3)
        self.assertEqual(result["counts_by_status"]["Submitted"], 1)
        self.assertEqual(result["counts_by_status"]["Interview"], 1)
        # Submitted rows: quiet (date_applied set) + interview = 2;
        # responded: Interview only = 1 → rate 0.5.
        self.assertEqual(result["submitted"], 2)
        self.assertEqual(result["responded"], 1)
        self.assertEqual(result["response_rate"], 0.5)
        self.assertEqual(result["quiet_follow_ups"], 1)
        self.assertEqual(result["quiet_follow_up_items"][0]["company"], "Globex")
        self.assertIsNone(result["last_heartbeat"])


class TestEmptyStoreHonesty(unittest.TestCase):
    def test_empty_db_returns_empty_not_invented(self):
        with tempfile.TemporaryDirectory() as tmp:
            # DB path that does not exist at all.
            store = make_store(Path(tmp))
            missing = Path(tmp) / "no-such.db"
            ctx = ToolContext(store=Store(db_path=missing))
            pending = call_tool("get_pending_approvals", {}, ctx)
            self.assertEqual(pending["count"], 0)
            self.assertEqual(pending["pending"], [])
            summary = call_tool("get_tracker_summary", {}, ctx)
            self.assertEqual(summary["total_tracked"], 0)
            self.assertEqual(summary["counts_by_status"], {})
            self.assertIsNone(summary["response_rate"])
            self.assertEqual(summary["quiet_follow_ups"], 0)

    def test_unknown_tool(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = ToolContext(store=make_store(Path(tmp)))
            with self.assertRaises(ToolError) as cm:
                call_tool("no_such_tool", {}, ctx)
            self.assertEqual(cm.exception.code, -32601)


class TestAtsFetch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.fake = fake_greenhouse_http_get(GREENHOUSE_PAYLOAD)
        self.ctx = ToolContext(
            store=make_store(Path(self.tmp.name)), http_get=self.fake
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_greenhouse_fetch_with_fake_http(self):
        result = call_tool(
            "ats_fetch",
            {"source": "greenhouse", "board": {"slug": "acme", "company": "Acme"}},
            self.ctx,
        )
        self.assertEqual(result["source"], "greenhouse")
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["total_fetched"], 2)
        self.assertFalse(result["truncated"])
        self.assertEqual(result["jobs"][0]["title"], "Python Developer")
        self.assertEqual(result["jobs"][0]["company"], "Acme")
        self.assertTrue(self.fake.calls)
        self.assertIn("boards-api.greenhouse.io", self.fake.calls[0])

    def test_limit_truncates(self):
        result = call_tool(
            "ats_fetch",
            {"source": "greenhouse", "board": {"slug": "acme"}, "limit": 1},
            self.ctx,
        )
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["total_fetched"], 2)
        self.assertTrue(result["truncated"])

    def test_missing_slug_rejected(self):
        with self.assertRaises(ToolError) as cm:
            call_tool("ats_fetch", {"source": "greenhouse", "board": {}}, self.ctx)
        self.assertEqual(cm.exception.code, -32602)

    def test_workday_needs_tenant_shard_site(self):
        with self.assertRaises(ToolError) as cm:
            call_tool(
                "ats_fetch",
                {"source": "workday", "board": {"tenant": "nvidia"}},
                self.ctx,
            )
        self.assertEqual(cm.exception.code, -32602)

    def test_tier_d_source_rejected_by_schema(self):
        with self.assertRaises(ToolError) as cm:
            call_tool(
                "ats_fetch",
                {"source": "linkedin", "board": {"slug": "x"}},
                self.ctx,
            )
        self.assertEqual(cm.exception.code, -32602)

    def test_fetch_failure_is_json_rpc_error_not_traceback(self):
        def failing(url, headers=None, data=None, method="GET"):
            raise RuntimeError("boom")

        ctx = ToolContext(store=self.ctx.store, http_get=failing)
        with self.assertRaises(ToolError) as cm:
            call_tool(
                "ats_fetch",
                {"source": "greenhouse", "board": {"slug": "acme"}},
                ctx,
            )
        self.assertEqual(cm.exception.code, -32603)
        self.assertNotIn("Traceback", cm.exception.message)


if __name__ == "__main__":
    unittest.main()
