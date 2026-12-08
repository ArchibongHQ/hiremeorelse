# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — one-way Notion sync tests. AGPL-3.0.
"""Tests for hiremeorelse.notion_sync (PRD §10, R8; audit gap G3)
and the sidecar Notion endpoints. No live network anywhere: the
Notion API is a fake request function that records its calls."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from hiremeorelse.notion_sync import (
    NotionConfig,
    NotionError,
    NotionNotConfigured,
    fetch_database_schema,
    notion_key,
    plan_sync,
    publish,
    query_page_by_key,
    row_to_properties,
)

try:
    import fastapi  # noqa: F401
    from fastapi.testclient import TestClient
    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False

if HAS_FASTAPI:
    from hiremeorelse.sidecar import SidecarState, create_app

SCHEMA_RESPONSE = {
    "properties": {
        "Company": {"type": "title"},
        "Role": {"type": "rich_text"},
        "Status": {"type": "select",
                   "select": {"options": [
                       {"name": "Submitted"}, {"name": "Interview"},
                       {"name": "Rejected"}, {"name": "Offer"},
                       {"name": "Discovered"}]}},
        "Fit score": {"type": "number"},
        "Priority/Flag": {"type": "rich_text"},
        "URL": {"type": "url"},
        "Date applied": {"type": "date"},
        "Next action": {"type": "rich_text"},
        "Key": {"type": "rich_text"},
    }
}


def _row(job_id="lead-001", company="Acme Corp",
         title="Software Engineer, Backend", status="Submitted",
         fit=88, priority="high", url="https://example.com/j/1",
         applied="2026-12-01", last_update="2026-12-01"):
    return {"job_id": job_id, "company": company, "position_title": title,
            "status": status, "apply_url": url, "date_applied": applied,
            "last_update": last_update,
            "assessment_json": json.dumps(
                {"fit_score": fit, "priority": priority}),
            "materials_json": json.dumps(
                {"tailored_resume_pdf": "/secret/resume.pdf",
                 "cover_letter": "/secret/letter.pdf"}),
            "contacts_json": json.dumps({"contact_1": "Jane Recruiter"})}


class FakeNotion:
    """Fake Notion API: records every call, answers schema + queries
    from an in-memory key -> page id map, and 'creates' pages."""

    def __init__(self, existing=None, schema=None, fail_on_create=None):
        self.calls: list[tuple] = []
        self.existing = dict(existing or {})
        self.schema = schema if schema is not None else SCHEMA_RESPONSE
        self.fail_on_create = set(fail_on_create or [])
        self.created = 0

    def __call__(self, method, url, payload, token):
        self.calls.append((method, url, payload))
        if method == "GET" and "/databases/" in url:
            return json.loads(json.dumps(self.schema))
        if method == "POST" and url.endswith("/query"):
            key = ((payload or {}).get("filter") or {}).get("rich_text", {}).get("equals", "")
            page_id = self.existing.get(key)
            return {"results": [{"id": page_id}] if page_id else []}
        if method == "POST" and url.endswith("/pages"):
            key = ""
            props = (payload or {}).get("properties") or {}
            key_prop = props.get("Key", {}).get("rich_text", [])
            if key_prop:
                key = key_prop[0].get("text", {}).get("content", "")
            if key in self.fail_on_create:
                raise NotionError("simulated create failure")
            self.created += 1
            return {"id": f"page-{self.created}"}
        if method == "PATCH" and "/pages/" in url:
            return {"id": url.rsplit("/", 1)[-1]}
        raise AssertionError(f"unexpected call {method} {url}")

    def write_calls(self):
        return [c for c in self.calls
                if c[0] in ("PATCH",) or (c[0] == "POST" and c[1].endswith("/pages"))]


class TestNotionKey(unittest.TestCase):
    def test_stable_across_case_and_whitespace(self):
        self.assertEqual(notion_key("Acme Corp", "Software Engineer, Backend"),
                         notion_key("  ACME  corp ", "software engineer, backend"))

    def test_company_and_role_both_matter(self):
        self.assertNotEqual(notion_key("Acme Corp", "Engineer"),
                            notion_key("Acme Corp", "Designer"))
        self.assertNotEqual(notion_key("Acme Corp", "Engineer"),
                            notion_key("Globex", "Engineer"))


class TestRowToProperties(unittest.TestCase):
    def test_metadata_only(self):
        props = row_to_properties(_row())
        blob = json.dumps(props)
        # Resume/cover-letter paths and contact names never leave.
        self.assertNotIn("resume.pdf", blob)
        self.assertNotIn("letter.pdf", blob)
        self.assertNotIn("Jane Recruiter", blob)
        self.assertNotIn("/secret/", blob)
        self.assertEqual(props["Company"]["title"][0]["text"]["content"], "Acme Corp")
        self.assertEqual(props["Status"]["select"]["name"], "Submitted")
        self.assertEqual(props["Fit score"]["number"], 88)
        self.assertEqual(props["Priority/Flag"]["rich_text"][0]["text"]["content"], "high")
        self.assertEqual(props["URL"]["url"], "https://example.com/j/1")
        self.assertEqual(props["Date applied"]["date"]["start"], "2026-12-01")
        self.assertIn("Next action", props)
        self.assertEqual(props["Key"]["rich_text"][0]["text"]["content"],
                         "acme corp|software engineer, backend")

    def test_empty_optional_fields_omitted(self):
        props = row_to_properties(_row(fit=None, priority="", url="", applied=""))
        self.assertNotIn("Fit score", props)
        self.assertNotIn("Priority/Flag", props)
        self.assertNotIn("URL", props)
        self.assertNotIn("Date applied", props)

    def test_fit_from_nested_breakdown(self):
        row = _row(fit=None)
        row["assessment_json"] = json.dumps({"fit": {"total": 76}})
        self.assertEqual(row_to_properties(row)["Fit score"]["number"], 76)


class TestPlanSync(unittest.TestCase):
    def test_create_for_new_update_for_existing(self):
        rows = [_row(job_id="lead-001"),
                _row(job_id="lead-002", company="Globex", title="Designer")]
        existing = {notion_key("Acme Corp", "Software Engineer, Backend"): "page-1"}
        plan = plan_sync(rows, lambda key: existing.get(key))
        self.assertEqual(
            [(p["job_id"], p["action"], p["page_id"]) for p in plan],
            [("lead-001", "update", "page-1"), ("lead-002", "create", None)])


class TestPublish(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(
            os.environ, {"HIREMEORELSE_NOTION_TOKEN": "secret-test-token"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def _config(self):
        return NotionConfig(enabled=True, database_id="db-123",
                            data_dir="~/.hiremeorelse")

    def test_dry_run_writes_nothing(self):
        fake = FakeNotion()
        report = publish(self._config(), [_row()], request_fn=fake, dry_run=True)
        self.assertTrue(report["dry_run"])
        self.assertEqual(fake.write_calls(), [])
        self.assertEqual(len(report["plan"]), 1)
        self.assertEqual(report["plan"][0]["action"], "create")

    def test_publish_creates_and_updates(self):
        existing = {notion_key("Acme Corp", "Software Engineer, Backend"): "page-1"}
        fake = FakeNotion(existing=existing)
        report = publish(self._config(),
                         [_row(job_id="lead-001"),
                          _row(job_id="lead-002", company="Globex", title="Designer")],
                         request_fn=fake, dry_run=False)
        self.assertFalse(report["dry_run"])
        self.assertEqual((report["created"], report["updated"]), (1, 1))
        self.assertEqual(report["errors"], [])

    def test_publish_records_per_row_error_and_continues(self):
        fake = FakeNotion(fail_on_create={
            notion_key("Globex", "Designer")})
        report = publish(self._config(),
                         [_row(job_id="lead-001"),
                          _row(job_id="lead-002", company="Globex", title="Designer")],
                         request_fn=fake, dry_run=False)
        self.assertEqual(report["created"], 1)
        self.assertEqual(len(report["errors"]), 1)
        self.assertEqual(report["errors"][0]["job_id"], "lead-002")

    def test_missing_property_fails_fast_before_any_write(self):
        schema = json.loads(json.dumps(SCHEMA_RESPONSE))
        del schema["properties"]["Key"]
        fake = FakeNotion(schema=schema)
        with self.assertRaises(NotionError) as ctx:
            publish(self._config(), [_row()], request_fn=fake, dry_run=True)
        self.assertIn("'Key'", str(ctx.exception))
        self.assertEqual(fake.write_calls(), [])

    def test_missing_status_option_fails_fast(self):
        schema = json.loads(json.dumps(SCHEMA_RESPONSE))
        schema["properties"]["Status"]["select"]["options"] = [
            {"name": "Submitted"}]
        fake = FakeNotion(schema=schema)
        with self.assertRaises(NotionError) as ctx:
            publish(self._config(),
                    [_row(status="Interview")], request_fn=fake, dry_run=True)
        self.assertIn("Interview", str(ctx.exception))

    def test_not_configured(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            cfg = NotionConfig(enabled=False, database_id="")
            with self.assertRaises(NotionNotConfigured):
                publish(cfg, [_row()], request_fn=FakeNotion(), dry_run=True)
        cfg = self._config()
        cfg.enabled = False
        with self.assertRaises(NotionNotConfigured):
            publish(cfg, [_row()], request_fn=FakeNotion(), dry_run=True)
        cfg = NotionConfig(enabled=True, database_id="db-123")
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(NotionNotConfigured) as ctx:
                publish(cfg, [_row()], request_fn=FakeNotion(), dry_run=True)
            self.assertIn("HIREMEORELSE_NOTION_TOKEN", str(ctx.exception))

    def test_query_page_by_key(self):
        fake = FakeNotion(existing={"acme corp|engineer": "page-9"})
        cfg = self._config()
        self.assertEqual(query_page_by_key(cfg, "acme corp|engineer", fake), "page-9")
        self.assertIsNone(query_page_by_key(cfg, "nobody|nothing", fake))


class TestNotionConfig(unittest.TestCase):
    def test_token_never_in_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ,
                                 {"HIREMEORELSE_NOTION_TOKEN": "secret-test-token"}):
                cfg = NotionConfig(enabled=True, database_id="db-123",
                                   data_dir=tmp)
                cfg.save()
                saved = json.loads((Path(tmp) / "notion.json").read_text())
            self.assertNotIn("secret-test-token", json.dumps(saved))
            self.assertEqual(saved["database_id"], "db-123")
            loaded = NotionConfig.from_env_and_file(tmp)
            self.assertEqual((loaded.enabled, loaded.database_id),
                             (True, "db-123"))


@unittest.skipUnless(HAS_FASTAPI, "FastAPI not installed (sidecar extra)")
class TestNotionEndpoints(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.state = SidecarState(
            db_path=tmp / "test.db", data_dir=tmp / "data")
        self.client = TestClient(create_app(self.state))
        self.fake = FakeNotion()
        patcher = mock.patch("hiremeorelse.notion_sync.notion_request",
                             self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.env = mock.patch.dict(
            os.environ, {"HIREMEORELSE_NOTION_TOKEN": "secret-test-token"})
        self.env.start()
        self.addCleanup(self.env.stop)
        conn = self.state.connect()
        conn.execute(
            "INSERT INTO leads(id, title, company, source, apply_url)"
            " VALUES ('lead-001', 'Software Engineer, Backend',"
            " 'Acme Corp', 'Greenhouse', 'https://example.com/j/1')")
        conn.execute(
            "INSERT INTO tracker(job_id, position_title, company, status,"
            " date_applied, last_update, assessment_json, apply_url)"
            " VALUES ('lead-001', 'Software Engineer, Backend',"
            " 'Acme Corp', 'Submitted', '2026-12-01', '2026-12-01',"
            " '{\"fit_score\": 88}', 'https://example.com/j/1')")
        conn.commit()
        conn.close()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_dry_run_then_publish(self):
        r = self.client.patch("/api/v1/notion",
                              json={"enabled": True, "database_id": "db-123"})
        self.assertEqual(r.status_code, 200, r.text)
        r = self.client.post("/api/v1/notion/dry-run")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["dry_run"])
        self.assertEqual(len(r.json()["plan"]), 1)
        writes_before = len(self.fake.write_calls())
        r = self.client.post("/api/v1/notion/publish")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["created"], 1)
        self.assertGreater(len(self.fake.write_calls()), writes_before)

    def test_publish_without_token_is_409(self):
        self.client.patch("/api/v1/notion",
                          json={"enabled": True, "database_id": "db-123"})
        with mock.patch.dict(os.environ, {}, clear=True):
            r = self.client.post("/api/v1/notion/dry-run")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"]["code"], "notion_not_configured")


if __name__ == "__main__":
    unittest.main()
