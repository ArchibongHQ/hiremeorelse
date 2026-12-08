# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — One-way Notion sync (PRD §10, R8; audit gap G3). AGPL-3.0.
"""One-way publish from the local tracker to a Notion database (PRD R8).

Strictly unidirectional: local tracker -> Notion, no write-back ever.
Only metadata syncs — company, role, status, fit score,
priority/flag, URL, date applied, next action — never resume or
cover-letter contents. The local store stays authoritative.

Stable identification: each job maps to exactly one Notion page via a
key computed from lower-cased company + role, so re-syncs upsert
instead of duplicating. Page bodies are never written at all — only
properties — so there is nothing to rebuild and no later sync can
overwrite a note the user wrote on the page.

Dry-run first: :func:`publish` with ``dry_run=True`` (and the sidecar
``POST /api/v1/notion/dry-run``) fetches the database schema, checks
every required property and every status option the plan needs, and
reports the rows it would push — and writes nothing. A misconfigured
database fails fast with the missing pieces named, instead of
half-filling rows.

The user creates the database with these properties (exact names and
types — the dry-run checks them):

- ``Company`` (title), ``Role`` (rich text), ``Status`` (select),
  ``Fit score`` (number), ``Priority/Flag`` (rich text),
  ``URL`` (url), ``Date applied`` (date), ``Next action`` (rich text),
  ``Key`` (rich text — the dedup key, never edited by hand).

Secrets: the integration token comes from the environment only
(``HIREMEORELSE_NOTION_TOKEN``) — never from a file, never in chat,
never in code, never in a log. The desktop shell stores the token
the user types in Settings in the OS keychain and hands it to the
sidecar child through its environment at spawn — the same pattern as
the other keys. Non-secrets (database ID, enabled flag) live in
``notion.json`` under the data dir, written atomically, exactly like
``heartbeat.json``.

This uses the Notion API directly (an internal integration token).
No Notion MCP server is needed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from hiremeorelse.atomic import atomic_write_json
from hiremeorelse.tracker import suggest_next_action
from mcp_server.store import days_since

NOTION_API_BASE = "https://api.notion.com/v1"
NOTION_API_VERSION = "2022-06-28"
REQUEST_TIMEOUT_SECONDS = 30

ENV_NOTION_TOKEN = "HIREMEORELSE_NOTION_TOKEN"

# Property name -> Notion type. The dry-run checks the database has
# exactly these, so a typo in the user's database fails fast instead
# of silently dropping a column.
REQUIRED_PROPERTIES = {
    "Company": "title",
    "Role": "rich_text",
    "Status": "select",
    "Fit score": "number",
    "Priority/Flag": "rich_text",
    "URL": "url",
    "Date applied": "date",
    "Next action": "rich_text",
    "Key": "rich_text",
}


class NotionError(ValueError):
    """A Notion sync step failed (config, schema, or the API)."""


class NotionNotConfigured(NotionError):
    """The sync is off or missing a piece — nothing was sent."""


@dataclass
class NotionConfig:
    """Non-secret Notion settings (the token lives in env only)."""

    enabled: bool = False
    database_id: str = ""
    data_dir: str = "~/.hiremeorelse"

    @classmethod
    def from_env_and_file(cls, data_dir: str | Path | None = None) -> "NotionConfig":
        """Load settings: JSON file ``notion.json`` under the data dir
        for non-secrets, env vars for the database ID when set. The
        token is read from the env var ONLY — never from the file."""
        data_dir = Path(data_dir).expanduser() if data_dir else Path("~/.hiremeorelse").expanduser()
        cfg: dict = {}
        config_file = data_dir / "notion.json"
        try:
            loaded = json.loads(config_file.read_text())
            if isinstance(loaded, dict):
                cfg = loaded
        except (OSError, json.JSONDecodeError):
            cfg = {}
        enabled_env = os.environ.get("HIREMEORELSE_NOTION_ENABLED")
        if enabled_env is not None:
            enabled = enabled_env.strip().lower() in ("1", "true", "yes", "on")
        else:
            enabled = bool(cfg.get("enabled", False))
        return cls(
            enabled=enabled,
            database_id=os.environ.get(
                "HIREMEORELSE_NOTION_DATABASE_ID",
                cfg.get("database_id", "")),
            data_dir=str(data_dir),
        )

    def token(self) -> str:
        """Integration token — env var only, never from a file."""
        return os.environ.get(ENV_NOTION_TOKEN, "")

    def token_present(self) -> bool:
        return bool(self.token())

    def save(self) -> None:
        """Persist non-secrets (never the token)."""
        data_dir = Path(self.data_dir).expanduser()
        data_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_json(data_dir / "notion.json", {
            "enabled": self.enabled,
            "database_id": self.database_id,
        })

    def to_dict(self) -> dict:
        return {
            "enabled": self.enabled,
            "database_id": self.database_id,
            "token_present": self.token_present(),
        }


def notion_key(company: str, role: str) -> str:
    """Stable dedup key: lower-cased company + role, whitespace
    collapsed. The same job always computes the same key, so a
    re-sync finds its page instead of creating a duplicate."""
    company = re.sub(r"\s+", " ", (company or "").strip().lower())
    role = re.sub(r"\s+", " ", (role or "").strip().lower())
    return f"{company}|{role}"


def _assessment(row: dict) -> dict:
    """The row's assessment blob as a dict. Sidecar rows already
    parse it (``SidecarState.tracker_rows``); raw SQLite rows carry
    it as a JSON string — accept both."""
    raw = row.get("assessment_json") or "{}"
    if isinstance(raw, dict):
        return raw
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        data = {}
    return data if isinstance(data, dict) else {}


def _fit_score(row: dict) -> float | None:
    assessment = _assessment(row)
    score = assessment.get("fit_score")
    if score is None:
        fit = assessment.get("fit")
        if isinstance(fit, dict):
            score = fit.get("total")
    if score is None:
        return None
    try:
        return float(score)
    except (TypeError, ValueError):
        return None


def row_to_properties(row: dict) -> dict:
    """One tracker row as Notion properties — metadata only.

    Company, role, status, fit score, priority/flag, URL, date
    applied, next action, and the dedup key. Nothing from
    ``materials_json`` (resume/cover-letter links) or
    ``contacts_json`` leaves the machine, and the fit breakdown stays
    local — only the headline score syncs.
    """
    company = row.get("company", "")
    title = row.get("position_title", "")
    assessment = _assessment(row)
    last = row.get("last_update") or row.get("date_applied") or ""
    quiet = days_since(last) or 0
    properties: dict = {
        "Company": {"title": [{"text": {"content": company}}]},
        "Role": {"rich_text": [{"text": {"content": title}}]},
        "Status": {"select": {"name": row.get("status", "")}},
        "Next action": {"rich_text": [{"text": {"content":
            suggest_next_action(row.get("status", ""), quiet)}}]},
        "Key": {"rich_text": [{"text": {"content":
            notion_key(company, title)}}]},
    }
    score = _fit_score(row)
    if score is not None:
        properties["Fit score"] = {"number": score}
    priority = str(assessment.get("priority") or "")
    if priority:
        properties["Priority/Flag"] = {"rich_text": [{"text": {"content": priority}}]}
    url = row.get("apply_url", "")
    if url:
        properties["URL"] = {"url": url}
    applied = row.get("date_applied", "")
    if applied:
        properties["Date applied"] = {"date": {"start": applied}}
    return properties


# --- transport ---------------------------------------------------------------

def notion_request(method: str, url: str, payload: dict | None,
                   token: str) -> dict:
    """One Notion API call (urllib, stdlib only). Raises
    :class:`NotionError` on any HTTP or network failure, naming the
    status — the caller decides whether to continue or fail."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Authorization", f"Bearer {token}")
    request.add_header("Notion-Version", NOTION_API_VERSION)
    request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8")[:300]
        except Exception:  # noqa: BLE001 - best-effort error detail
            pass
        raise NotionError(
            f"Notion API {method} {url} failed with HTTP {exc.code}"
            + (f": {detail}" if detail else "")) from exc
    except urllib.error.URLError as exc:
        raise NotionError(
            f"Notion API {method} {url} unreachable: {exc}") from exc


# --- plan + publish -----------------------------------------------------------

def query_page_by_key(config: NotionConfig, key: str,
                      request_fn=None) -> str | None:
    """The Notion page id already holding ``key``, or None. One
    filtered query — the key is unique by construction, so at most
    one page matches."""
    request_fn = request_fn or notion_request
    result = request_fn(
        "POST", f"{NOTION_API_BASE}/databases/{config.database_id}/query",
        {"filter": {"property": "Key", "rich_text": {"equals": key}},
         "page_size": 1},
        config.token())
    results = result.get("results") or []
    if not results:
        return None
    return str(results[0].get("id") or "")


def fetch_database_schema(config: NotionConfig,
                          request_fn=None) -> dict:
    """The database's properties (name -> type) and Status select
    options. Read-only — used by the dry-run to check the setup
    before anything is written."""
    request_fn = request_fn or notion_request
    result = request_fn(
        "GET", f"{NOTION_API_BASE}/databases/{config.database_id}",
        None, config.token())
    properties = {}
    for name, spec in (result.get("properties") or {}).items():
        properties[name] = spec.get("type", "")
    status_spec = (result.get("properties") or {}).get("Status") or {}
    options = {str(o.get("name", ""))
               for o in (status_spec.get("select") or {}).get("options", [])}
    return {"properties": properties, "status_options": options}


def _check_schema(config: NotionConfig, rows: list[dict],
                  request_fn=None) -> dict:
    """Fail fast when the database cannot take the plan: a required
    property missing or mistyped, or a Status option the plan needs
    that the database does not have. Returns the schema info for the
    report; raises :class:`NotionError` naming the missing pieces."""
    schema = fetch_database_schema(config, request_fn)
    missing = []
    for name, expected in REQUIRED_PROPERTIES.items():
        actual = schema["properties"].get(name)
        if actual is None:
            missing.append(f"{name!r} ({expected}) is missing")
        elif actual != expected:
            missing.append(
                f"{name!r} is {actual}, not {expected}")
    if missing:
        raise NotionError(
            "Notion database is missing required properties: "
            + "; ".join(missing)
            + ". Create them in Notion (see docs/NOTION-SYNC.md), "
              "then run the dry-run again.")
    needed = {str(r.get("status", "")) for r in rows}
    unknown_options = sorted(s for s in needed if s not in schema["status_options"])
    if unknown_options:
        raise NotionError(
            "Notion Status select is missing options the tracker uses: "
            + ", ".join(repr(s) for s in unknown_options)
            + ". Add them as select options in Notion, then run the "
              "dry-run again.")
    return schema


def plan_sync(rows: list[dict], lookup_fn) -> list[dict]:
    """The sync plan: one entry per row — ``create`` when no page
    holds its key yet, ``update`` when one does. Pure computation,
    no writes."""
    plan = []
    for row in rows:
        key = notion_key(row.get("company", ""), row.get("position_title", ""))
        page_id = lookup_fn(key)
        plan.append({
            "action": "update" if page_id else "create",
            "page_id": page_id,
            "job_id": row.get("job_id", ""),
            "key": key,
            "properties": row_to_properties(row),
        })
    return plan


def publish(config: NotionConfig, rows: list[dict], *,
            request_fn=None, dry_run: bool = False) -> dict:
    """Publish tracker rows to Notion (or dry-run the publish).

    Order: refuse when not configured (disabled, no database, no
    token) -> check the database schema (fail fast, nothing written)
    -> build the plan (one filtered query per row) -> dry-run stops
    here and reports the plan; a real publish creates missing pages
    and patches properties on existing ones. A per-row API failure is
    recorded in ``errors`` and the rest still sync — one bad row
    never blocks the batch.
    """
    if not config.enabled:
        raise NotionNotConfigured(
            "Notion sync is not enabled: turn it on in Settings first")
    if not config.database_id:
        raise NotionNotConfigured(
            "No Notion database ID is set: create a database in Notion "
            "and save its ID in Settings first (see docs/NOTION-SYNC.md)")
    if not config.token_present():
        raise NotionNotConfigured(
            "No Notion integration token is set: put it in the "
            f"{ENV_NOTION_TOKEN} environment variable (via the OS "
            "keychain in the desktop app) — never in a file")
    request_fn = request_fn or notion_request
    _check_schema(config, rows, request_fn)
    plan = plan_sync(rows, lambda key: query_page_by_key(
        config, key, request_fn))
    report: dict = {
        "dry_run": dry_run,
        "created": 0,
        "updated": 0,
        "errors": [],
        "plan": plan,
    }
    if dry_run:
        return report
    for item in plan:
        try:
            if item["action"] == "create":
                request_fn(
                    "POST", f"{NOTION_API_BASE}/pages",
                    {"parent": {"database_id": config.database_id},
                     "properties": item["properties"]},
                    config.token())
                report["created"] += 1
            else:
                request_fn(
                    "PATCH",
                    f"{NOTION_API_BASE}/pages/{item['page_id']}",
                    {"properties": item["properties"]},
                    config.token())
                report["updated"] += 1
        except NotionError as exc:
            report["errors"].append(
                {"job_id": item["job_id"], "error": str(exc)})
    return report


# --- CLI -----------------------------------------------------------------------

def _tracker_rows(db_path: str | Path | None,
                  data_dir: str | Path) -> list[dict]:
    import hiremeorelse.db as dbmod

    data_dir = Path(data_dir).expanduser()
    data_dir.mkdir(parents=True, exist_ok=True)
    path = Path(db_path) if db_path else data_dir / "hiremeorelse.db"
    conn = dbmod.connect(str(path))
    try:
        dbmod.init_db(conn)
        rows = conn.execute("SELECT * FROM tracker").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    """CLI: dry-run or publish the Notion sync from the tracker."""
    parser = argparse.ArgumentParser(
        description="One-way Notion sync: local tracker -> Notion (metadata only)")
    parser.add_argument("--db", default=None, help="SQLite DB path")
    parser.add_argument("--data-dir", default="~/.hiremeorelse",
                        help="Data dir (notion.json lives here)")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dry-run", action="store_true",
                       help="Preview the rows and schema check; write nothing")
    group.add_argument("--publish", action="store_true",
                       help="Publish the tracker to Notion")
    args = parser.parse_args(argv)
    config = NotionConfig.from_env_and_file(args.data_dir)
    rows = _tracker_rows(args.db, args.data_dir)
    try:
        report = publish(config, rows, dry_run=args.dry_run)
    except NotionError as exc:
        print(f"Notion sync refused: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0 if not report["errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
