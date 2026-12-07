# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — sidecar tests. AGPL-3.0.
"""Tests for hiremeorelse.sidecar (FastAPI). Skipped when FastAPI is
absent — the sidecar is an optional extra (pip install '.[sidecar]').
No live network, no live LLM, no live browser anywhere in this suite.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
    from starlette.websockets import WebSocketDisconnect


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
        self.assertEqual(r.json(), {"status": "ok", "schema_version": 2})

    def test_dashboard_empty(self) -> None:
        r = self.client.get("/api/v1/dashboard/summary")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["pending_approvals"], 0)
        self.assertEqual(r.json()["response_rate"], 0.0)

    def test_patch_tracker_status_transition(self) -> None:
        # Review fix (7 Dec 2026): PATCH status passed the status string
        # (not the row dict) to transition_status, so every status PATCH
        # 500'd with AttributeError.
        self._seed_tracker_row("lead-010")
        r = self.client.patch("/api/v1/tracker/lead-010",
                              json={"status": "Gate Passed"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["status"], "Gate Passed")

    def test_patch_tracker_illegal_transition_is_409(self) -> None:
        self._seed_tracker_row("lead-011")
        r = self.client.patch("/api/v1/tracker/lead-011",
                              json={"status": "Offer"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "illegal_transition")

    def test_patch_tracker_concurrent_patches_keep_both_fields(self) -> None:
        # Review fix (7 Dec 2026): two concurrent PATCHes read the same
        # stale row and the second writer silently overwrote the first's
        # change (lost update, reproduced 2/10 rounds). BEGIN IMMEDIATE
        # serialises the writers, so both fields must survive.
        import threading

        from fastapi.testclient import TestClient as _TC

        self._seed_tracker_row("lead-012")
        app = create_app(self.state)
        errors: list[str] = []

        def patch_notes(rounds: int) -> None:
            client = _TC(app)
            try:
                for i in range(rounds):
                    r = client.patch("/api/v1/tracker/lead-012",
                                     json={"notes": f"notes-{i}"})
                    if r.status_code != 200:
                        errors.append(f"notes: {r.status_code} {r.text}")
            finally:
                client.close()

        def patch_priority(rounds: int) -> None:
            client = _TC(app)
            try:
                for i in range(rounds):
                    r = client.patch("/api/v1/tracker/lead-012",
                                     json={"priority": f"prio-{i}"})
                    if r.status_code != 200:
                        errors.append(f"priority: {r.status_code} {r.text}")
            finally:
                client.close()

        rounds = 10
        t1 = threading.Thread(target=patch_notes, args=(rounds,))
        t2 = threading.Thread(target=patch_priority, args=(rounds,))
        t1.start()
        t2.start()
        t1.join(timeout=30)
        t2.join(timeout=30)
        self.assertEqual(errors, [])
        rows = self.client.get("/api/v1/tracker").json()
        row = next(r for r in rows if r["job_id"] == "lead-012")
        self.assertEqual(row["notes"], f"notes-{rounds - 1}")
        # Priority lives inside assessment_json.
        self.assertEqual(row["assessment_json"].get("priority"),
                         f"prio-{rounds - 1}")

    def test_patch_tracker_resume_via_form(self) -> None:
        # The Notion template's "Résumé Form?" column: PATCH accepts a
        # boolean, persists it, reports it back as a bool, and includes
        # it in both exports. A non-boolean is a 400, not a silent cast.
        self._seed_tracker_row("lead-013")
        rows = self.client.get("/api/v1/tracker").json()
        row = next(r for r in rows if r["job_id"] == "lead-013")
        self.assertIs(row["resume_via_form"], False)
        r = self.client.patch("/api/v1/tracker/lead-013",
                              json={"resume_via_form": True})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIs(r.json()["resume_via_form"], True)
        rows = self.client.get("/api/v1/tracker").json()
        row = next(r for r in rows if r["job_id"] == "lead-013")
        self.assertIs(row["resume_via_form"], True)
        csv_text = self.client.get("/api/v1/tracker/export?format=csv").text
        header, *lines = csv_text.strip().splitlines()
        self.assertIn("resume_via_form", header.split(","))
        json_text = self.client.get("/api/v1/tracker/export?format=json").text
        self.assertIn('"resume_via_form": true', json_text)
        r = self.client.patch("/api/v1/tracker/lead-013",
                              json={"resume_via_form": "yes"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"]["code"], "bad_patch")

    def _seed_tracker_row(self, job_id: str) -> None:
        conn = self.state.connect()
        conn.execute(
            "INSERT INTO leads(id, title, company, source, apply_url)"
            " VALUES (?, 'Engineer', 'Acme', 'Greenhouse',"
            " 'https://example.com/j/1')",
            (job_id,),
        )
        conn.execute(
            "INSERT INTO tracker(job_id, position_title, company, status,"
            " assessment_json) VALUES (?, 'Engineer', 'Acme', 'Discovered', '{}')",
            (job_id,),
        )
        conn.commit()
        conn.close()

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

    def _enqueue_body(self, card_id: str = "lead-200",
                      status: str = "ready_for_approval") -> dict:
        return {
            "lead": {
                "card_id": card_id, "company": "Acme",
                "title": "Backend Engineer", "location": "Remote (Nigeria)",
                "work_mode": "remote", "source": "greenhouse",
                "source_url": "https://boards.greenhouse.io/acme/jobs/1",
                "date_posted": "2026-12-07",
                "fit": {"total": 82.0, "band": "strong",
                        "dimensions": {"role": 12.0, "stack": 16.0,
                                       "proof": 14.0, "seniority": 20.0,
                                       "logistics": 9.0, "semantic": 11.0}},
            },
            "package": {
                "status": status,
                "resume_latex": "\\documentclass{article} tailored",
                "cover_letter_latex": "Dear team,",
                "diff": {"added": [], "removed": [], "moved": [],
                         "modified": []},
                "verification_passed": True, "verification_detail": [],
                "compiled": False, "compile_tool": "none", "reasons": [],
            },
            "cost_records": [{"cost_usd": 0.046}],
        }

    def test_enqueue_ready_package_creates_card_and_moves_tracker(self) -> None:
        # Pipeline -> sidecar -> queue: the card appears in the UI list
        # and the tracker row walks to Awaiting Approval.
        self._seed_tracker_row("lead-200")
        r = self.client.post("/api/v1/approvals/enqueue",
                             json=self._enqueue_body())
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["id"], "lead-200")
        self.assertEqual(r.json()["cost_usd"], 0.046)
        self.assertTrue(r.json()["tracker_updated"])
        cards = self.client.get("/api/v1/approvals").json()
        self.assertEqual(len(cards), 1)
        row = next(x for x in self.client.get("/api/v1/tracker").json()
                   if x["job_id"] == "lead-200")
        self.assertEqual(row["status"], "Awaiting Approval")

    def test_enqueue_card_survives_sidecar_restart(self) -> None:
        # The queue is persistent: a fresh SidecarState over the same
        # data dir still lists the enqueued card.
        from hiremeorelse.sidecar import SidecarState, create_app
        from fastapi.testclient import TestClient as _TC

        self._seed_tracker_row("lead-201")
        r = self.client.post("/api/v1/approvals/enqueue",
                             json=self._enqueue_body("lead-201"))
        self.assertEqual(r.status_code, 200, r.text)
        state2 = SidecarState(db_path=self.state.db_path,
                              data_dir=self.state.data_dir)
        client2 = _TC(create_app(state2))
        cards = client2.get("/api/v1/approvals").json()
        self.assertEqual([c["id"] for c in cards], ["lead-201"])

    def test_enqueue_not_ready_package_is_400(self) -> None:
        r = self.client.post(
            "/api/v1/approvals/enqueue",
            json=self._enqueue_body("lead-202", status="manual_review"))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"]["code"], "bad_enqueue")
        self.assertEqual(self.client.get("/api/v1/approvals").json(), [])

    def test_enqueue_duplicate_is_409(self) -> None:
        r1 = self.client.post("/api/v1/approvals/enqueue",
                              json=self._enqueue_body("lead-203"))
        self.assertEqual(r1.status_code, 200, r1.text)
        r2 = self.client.post("/api/v1/approvals/enqueue",
                              json=self._enqueue_body("lead-203"))
        self.assertEqual(r2.status_code, 409)
        self.assertEqual(r2.json()["error"]["code"], "duplicate_card")

    def test_enqueue_without_tracker_row_still_enqueues(self) -> None:
        r = self.client.post("/api/v1/approvals/enqueue",
                             json=self._enqueue_body("lead-204"))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse(r.json()["tracker_updated"])
        self.assertEqual(len(self.client.get("/api/v1/approvals").json()), 1)

    def test_approvals_return_contract_shape_the_ui_renders(self) -> None:
        # Approval wiring (7 Dec 2026): the sidecar used to return the
        # P3 presentation shape (card_id/job_summary), which the React
        # Approvals page cannot render (it reads card.lead.title and
        # card.diff.unchanged). It now returns the contract shape.
        self.state.queue.add(make_card("lead-205"))
        cards = self.client.get("/api/v1/approvals").json()
        self.assertEqual(len(cards), 1)
        card = cards[0]
        self.assertEqual(card["id"], "lead-205")
        self.assertEqual(card["lead"]["company"], "Acme Corp")
        self.assertEqual(card["lead"]["title"], "Software Engineer")
        self.assertEqual(card["lead"]["fit_score"], 82.0)
        self.assertEqual(card["lead"]["fit_breakdown"]["role"], 12.0)
        self.assertEqual(card["diff"]["added"], [])
        self.assertEqual(card["diff"]["unchanged"], [])
        self.assertTrue(card["verification"]["passed"])
        self.assertIsNone(card["verification"]["reason"])
        self.assertEqual(card["cost_usd"], 0.046)
        self.assertFalse(card["diff_viewed"])
        self.assertEqual(card["status"], "pending")
        one = self.client.get("/api/v1/approvals/lead-205").json()
        self.assertEqual(one["id"], "lead-205")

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
        # Review fix (7 Dec 2026): the badge must attest the NEW document
        # and the old diff must be re-reviewed.
        self.assertTrue(r.json()["verification"]["passed"])
        self.assertTrue(r.json()["verification"]["compiled"])
        self.assertFalse(r.json()["diff_viewed"])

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

    def test_settings_heartbeat_times_written_to_heartbeat_json(self) -> None:
        # Approval wiring (7 Dec 2026): PATCH /settings with
        # heartbeat_times writes heartbeat.json (the file the scheduler
        # reads), keeps per_day in sync, and GET reports the times.
        import json as _json

        ok = self.client.patch("/api/v1/settings", json={
            "roles": ["Software Engineer"], "locations": ["Remote"],
            "seniority": "mid",
            "heartbeat_times": ["08:00", "20:00"],
        })
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json()["heartbeat_times"], ["08:00", "20:00"])
        self.assertEqual(ok.json()["heartbeat_per_day"], 2)
        stored = _json.loads(
            (self.state.data_dir / "heartbeat.json").read_text())
        self.assertEqual(stored["times_per_day"], ["08:00", "20:00"])
        got = self.client.get("/api/v1/settings").json()
        self.assertEqual(got["heartbeat_times"], ["08:00", "20:00"])
        self.assertEqual(got["heartbeat_per_day"], 2)
        # A bad time is a 400, and the stored times are untouched.
        bad = self.client.patch("/api/v1/settings", json={
            "heartbeat_times": ["25:00"],
        })
        self.assertEqual(bad.status_code, 400)
        stored = _json.loads(
            (self.state.data_dir / "heartbeat.json").read_text())
        self.assertEqual(stored["times_per_day"], ["08:00", "20:00"])

    def test_corrupt_preferences_reported_not_500(self) -> None:
        # Review fix (7 Dec 2026): a corrupt preferences file 500'd every
        # settings endpoint and a valid update was unrecoverable without
        # hand-editing the file. Now GET reports it and PATCH overwrites
        # it with a fresh valid file.
        import json as _json

        self.state.preferences_path.write_text("{corrupt!!")
        r = self.client.get("/api/v1/settings")
        self.assertEqual(r.status_code, 200)
        self.assertIn("error", r.json())
        # The garbage itself is never echoed back.
        self.assertNotIn("{corrupt!!", _json.dumps(r.json()))
        ok = self.client.patch("/api/v1/settings", json={
            "roles": ["Software Engineer"], "locations": ["Remote"],
            "seniority": "mid",
        })
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(ok.json()["configured"])

    def test_corrupt_heartbeat_json_reported_in_settings(self) -> None:
        # Gstack informational (7 Dec 2026): a corrupt heartbeat.json
        # was swallowed silently in GET /settings, while a corrupt
        # preferences file surfaced as an error field. The times fall
        # back to the preferences value, but the corruption is named.
        import json as _json

        (self.state.data_dir / "heartbeat.json").write_text("{corrupt!!")
        r = self.client.get("/api/v1/settings")
        self.assertEqual(r.status_code, 200)
        self.assertIn("heartbeat_error", r.json())
        self.assertNotIn("{corrupt!!", _json.dumps(r.json()))

    def test_main_disables_uvicorn_access_log(self) -> None:
        # Gstack informational (7 Dec 2026): the WebSocket handshake
        # accepts ?token=, and uvicorn's access log records the request
        # line — with access logging on, the token lands in stdout
        # logs, contradicting "never logged".
        from hiremeorelse import sidecar as sidecar_mod

        calls: dict = {}

        class FakeUvicorn:
            @staticmethod
            def run(app, **kwargs):
                calls.update(kwargs)

        with mock.patch.dict(sys.modules, {"uvicorn": FakeUvicorn}), \
                mock.patch.object(sidecar_mod, "SidecarState"), \
                mock.patch.object(sidecar_mod, "create_app",
                                  return_value=object()):
            sidecar_mod.main(["--port", "8765"])
        self.assertIs(calls.get("access_log"), False)

    def test_corrupt_database_is_quarantined_not_503(self) -> None:
        # Approval wiring (7 Dec 2026): a corrupt DB used to 503 every
        # endpoint with no way back short of hand-deleting the file.
        # Now the corrupt file is renamed aside (never deleted), a
        # fresh database takes its place, /health reports "degraded"
        # with the quarantine path, and reads work again.
        from fastapi.testclient import TestClient as _TC

        import tempfile as _tf

        tmp = _tf.TemporaryDirectory()
        db_path = Path(tmp.name) / "corrupt.db"
        garbage = b"this is not a sqlite database at all"
        db_path.write_bytes(garbage)
        state = SidecarState(db_path=db_path, data_dir=Path(tmp.name) / "data")
        client = _TC(create_app(state))
        try:
            health = client.get("/api/v1/health")
            self.assertEqual(health.status_code, 200)
            self.assertEqual(health.json()["status"], "degraded")
            quarantined = Path(health.json()["database_quarantined"])
            self.assertTrue(quarantined.exists())
            self.assertEqual(quarantined.read_bytes(), garbage)
            self.assertEqual(quarantined.name[: len("corrupt.db.corrupt-")],
                             "corrupt.db.corrupt-")
            r = client.get("/api/v1/tracker")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json(), [])
            # The original path is a fresh, working database now.
            self.assertTrue(db_path.exists())
            self.assertEqual(client.get("/api/v1/health").json()["status"],
                             "degraded")
        finally:
            client.close()
            tmp.cleanup()

    def test_locked_database_is_not_quarantined(self) -> None:
        # A locked database is NOT corruption: the file must never be
        # renamed, and startup must not fail — the queue just starts
        # empty and records the load failure.
        import sqlite3 as _sqlite3

        conn = self.state.connect()
        conn.execute("BEGIN IMMEDIATE")
        try:
            state2 = SidecarState(db_path=self.state.db_path,
                                  data_dir=self.state.data_dir)
        finally:
            conn.rollback()
            conn.close()
        self.assertIsNone(state2.db_quarantined)
        self.assertTrue(state2.queue.load_errors)
        self.assertEqual(
            [p for p in Path(self._tmp.name).glob("*.corrupt-*")], [])
        # Once the lock clears, the same state reads the database.
        rows = state2.tracker_rows()
        self.assertEqual(rows, [])

    def test_master_resume_reupload_replaces_first(self) -> None:
        # Review fix (7 Dec 2026): the old code always INSERTed a new
        # profile row while load_profile returned the FIRST row, so a
        # corrected re-upload was silently ignored.
        self.client.post("/api/v1/settings/master-resume",
                         files={"file": ("resume.txt", b"FIRST master resume")})
        self.client.post("/api/v1/settings/master-resume",
                         files={"file": ("resume.txt", b"SECOND corrected resume")})
        conn = self.state.connect()
        rows = conn.execute(
            "SELECT master_resume_text FROM profiles").fetchall()
        conn.close()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "SECOND corrected resume")

    def test_master_resume_non_utf8_is_400_not_500(self) -> None:
        r = self.client.post("/api/v1/settings/master-resume",
                             files={"file": ("resume.txt", b"\xff\xfe bad bytes")})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"]["code"], "bad_encoding")

    def test_master_resume_oversize_is_413(self) -> None:
        r = self.client.post(
            "/api/v1/settings/master-resume",
            files={"file": ("resume.txt", b"x" * (1_048_576 + 1))})
        self.assertEqual(r.status_code, 413)
        self.assertEqual(r.json()["error"]["code"], "file_too_large")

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

    def test_master_resume_pdf_and_docx_accepted(self) -> None:
        # PDF/DOCX import landed (validation closeout, 7 Dec 2026): the
        # endpoint parses the file and stores the structured master
        # (name/email) plus the full extracted text.
        from test_resume_import import (
            RESUME_LINES, make_docx_bytes, make_pdf_bytes)
        r = self.client.post(
            "/api/v1/settings/master-resume",
            files={"file": ("resume.pdf", make_pdf_bytes(RESUME_LINES))})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["stored"])
        self.assertEqual(r.json()["full_name"], "Ada Lovelace")
        self.assertEqual(r.json()["email"], "ada@example.com")
        conn = self.state.connect()
        row = conn.execute(
            "SELECT full_name, email, master_resume_text FROM profiles"
        ).fetchone()
        conn.close()
        self.assertEqual(row[0], "Ada Lovelace")
        self.assertIn("Shipped the query engine", row[2])
        r = self.client.post(
            "/api/v1/settings/master-resume",
            files={"file": ("resume.docx", make_docx_bytes(RESUME_LINES))})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["full_name"], "Ada Lovelace")

    def test_master_resume_unparseable_pdf_is_400(self) -> None:
        r = self.client.post("/api/v1/settings/master-resume",
                             files={"file": ("resume.pdf", b"%PDF-1.4")})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"]["code"], "bad_master_resume")

    def test_master_resume_unsupported_type_is_415(self) -> None:
        r = self.client.post("/api/v1/settings/master-resume",
                             files={"file": ("resume.odt", b"junk")})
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


@unittest.skipUnless(HAS_FASTAPI, "FastAPI not installed (sidecar extra)")
class TestSidecarAuth(unittest.TestCase):
    """Opt-in localhost token: refused without it when set, open when not."""

    TOKEN = "fake-sidecar-token-for-test-only"

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.state = SidecarState(
            db_path=tmp / "test.db", data_dir=tmp / "data")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _client(self, token=None):
        return TestClient(create_app(self.state, token=token))

    def test_open_without_token(self) -> None:
        # No token configured (the default): every call works, no header.
        client = self._client()
        self.assertEqual(client.get("/api/v1/health").status_code, 200)
        self.assertEqual(client.get("/api/v1/dashboard/summary").status_code, 200)
        with client.websocket_connect("/ws/events"):
            pass

    def test_token_set_unauthenticated_get_refused(self) -> None:
        client = self._client(token=self.TOKEN)
        for path in ("/api/v1/health", "/api/v1/dashboard/summary",
                     "/api/v1/tracker", "/api/v1/settings"):
            r = client.get(path)
            self.assertEqual(r.status_code, 401, path)
            self.assertEqual(r.json()["error"]["code"], "unauthorized")

    def test_token_set_unauthenticated_post_refused(self) -> None:
        client = self._client(token=self.TOKEN)
        r = client.post("/api/v1/approvals/lead-000/viewed")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["error"]["code"], "unauthorized")

    def test_token_set_wrong_token_refused(self) -> None:
        client = self._client(token=self.TOKEN)
        r = client.get("/api/v1/health",
                       headers={"Authorization": "Bearer wrong-token"})
        self.assertEqual(r.status_code, 401)
        r = client.get("/api/v1/health",
                       headers={"Authorization": "Basic " + self.TOKEN})
        self.assertEqual(r.status_code, 401)

    def test_token_set_correct_token_allowed(self) -> None:
        client = self._client(token=self.TOKEN)
        headers = {"Authorization": f"Bearer {self.TOKEN}"}
        self.assertEqual(
            client.get("/api/v1/health", headers=headers).status_code, 200)
        # A POST that reaches its handler (unknown id -> 404, not 401).
        r = client.post("/api/v1/approvals/lead-000/viewed", headers=headers)
        self.assertEqual(r.status_code, 404)

    def test_token_read_from_env(self) -> None:
        # Sidecar-specific env wins over the shared one; either enables auth.
        with mock.patch.dict(os.environ,
                             {"HIREMEORELSE_SIDECAR_TOKEN": self.TOKEN,
                              "HIREMEORELSE_LOCAL_TOKEN": "shared-token"},
                             clear=False):
            client = TestClient(create_app(self.state))
            self.assertEqual(client.get("/api/v1/health").status_code, 401)
            self.assertEqual(
                client.get("/api/v1/health",
                           headers={"Authorization": f"Bearer {self.TOKEN}"}
                           ).status_code, 200)
        with mock.patch.dict(os.environ,
                             {"HIREMEORELSE_LOCAL_TOKEN": "shared-token"},
                             clear=False):
            os.environ.pop("HIREMEORELSE_SIDECAR_TOKEN", None)
            client = TestClient(create_app(self.state))
            self.assertEqual(client.get("/api/v1/health").status_code, 401)
            self.assertEqual(
                client.get("/api/v1/health",
                           headers={"Authorization": "Bearer shared-token"}
                           ).status_code, 200)

    def test_websocket_refused_without_token(self) -> None:
        client = self._client(token=self.TOKEN)
        with self.assertRaises(WebSocketDisconnect):
            with client.websocket_connect("/ws/events"):
                pass

    def test_websocket_accepted_with_bearer_header(self) -> None:
        client = self._client(token=self.TOKEN)
        with client.websocket_connect(
                "/ws/events",
                headers={"Authorization": f"Bearer {self.TOKEN}"}):
            pass

    def test_websocket_accepted_with_query_token(self) -> None:
        # Browsers cannot set a header on a WebSocket handshake.
        client = self._client(token=self.TOKEN)
        with client.websocket_connect(f"/ws/events?token={self.TOKEN}"):
            pass

    def test_websocket_refused_with_wrong_query_token(self) -> None:
        client = self._client(token=self.TOKEN)
        with self.assertRaises(WebSocketDisconnect):
            with client.websocket_connect("/ws/events?token=wrong-token"):
                pass


@unittest.skipUnless(HAS_FASTAPI, "FastAPI not installed (sidecar extra)")
class TestNotifications(unittest.TestCase):
    """Native desktop notification endpoints (notifications/).

    Skipped with the rest of the sidecar tests when FastAPI is
    absent — the sidecar is an optional extra. (Without this
    decorator the four tests below errored with NameError on a
    machine without FastAPI, because SidecarState is only imported
    when HAS_FASTAPI.)"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.state = SidecarState(
            db_path=tmp / "test.db", data_dir=tmp / "data")
        self.client = TestClient(create_app(self.state))

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_notifications_due_empty_when_off(self) -> None:
        # Default: notifications are off, so nothing is ever due.
        r = self.client.get("/api/v1/notifications/due")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["enabled"])
        self.assertEqual(r.json()["events"], [])

    def _enable_notifications(self) -> None:
        ok = self.client.patch("/api/v1/settings", json={
            "roles": ["Software Engineer"], "locations": ["Remote"],
            "seniority": "mid",
            "notifications_enabled": True, "notify_approvals": True,
            # 00:00-00:00 is an empty quiet window, so the test never
            # depends on the time of day it runs.
            "notify_quiet_start": "00:00", "notify_quiet_end": "00:00",
        })
        self.assertEqual(ok.status_code, 200, ok.text)

    def test_notifications_due_and_ack(self) -> None:
        self._enable_notifications()
        self.state.queue.add(make_card("card-n1"))
        r = self.client.get("/api/v1/notifications/due")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["enabled"])
        events = r.json()["events"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["kind"], "approvals")
        self.assertIn("1", events[0]["body"])
        # Undelivered events stay pending until acked.
        again = self.client.get("/api/v1/notifications/due").json()["events"]
        self.assertEqual(len(again), 1)
        ack = self.client.post(
            f"/api/v1/notifications/due/{events[0]['id']}/ack")
        self.assertEqual(ack.status_code, 200, ack.text)
        self.assertEqual(
            self.client.get("/api/v1/notifications/due").json()["events"], [])
        missing = self.client.post("/api/v1/notifications/due/nope/ack")
        self.assertEqual(missing.status_code, 404)

    def test_notifications_test_event_bypasses_master_switch(self) -> None:
        # "Send test notification" is an explicit user action: it works
        # even with notifications off, so it proves the channel.
        r = self.client.post("/api/v1/notifications/test")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["event"]["kind"], "test")
        due = self.client.get("/api/v1/notifications/due").json()
        self.assertEqual(len(due["events"]), 1)
        self.assertEqual(due["events"][0]["kind"], "test")

    def test_notifications_settings_do_not_touch_heartbeat(self) -> None:
        # Regression: adding notification fields must not change the
        # email heartbeat's schedule or behaviour.
        ok = self.client.patch("/api/v1/settings", json={
            "roles": ["Software Engineer"], "locations": ["Remote"],
            "seniority": "mid", "heartbeat_times": ["08:00", "20:00"],
            "notifications_enabled": True, "notify_digest": True,
        })
        self.assertEqual(ok.status_code, 200, ok.text)
        got = self.client.get("/api/v1/settings").json()
        self.assertEqual(got["heartbeat_times"], ["08:00", "20:00"])
        self.assertEqual(got["heartbeat_per_day"], 2)
        self.assertTrue(got["notifications_enabled"])
        self.assertTrue(got["notify_digest"])
        self.assertFalse(got["notify_approvals"])
        bad = self.client.patch("/api/v1/settings", json={
            "notify_quiet_start": "25:00",
        })
        self.assertEqual(bad.status_code, 400)



if __name__ == "__main__":
    unittest.main()
