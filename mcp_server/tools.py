# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 4 MCP Server + Heartbeat. AGPL-3.0.
"""The 7 MCP tools (PRD §11, D12) + input validation + dispatcher.

Tools (exact names from PRD §11):
- ``score_job_fit`` — score a raw JD against the user profile
  (JustHireMe parity; calls the real P1 ranking module).
- ``evaluate_lead_quality`` — run the deterministic gate, pass/fail
  with reasons (calls the real P1 gate module).
- ``extract_lead_intel`` — company, stack, seniority, red flags
  (calls the real P1 gate/ranking helpers, read-only).
- ``send_heartbeat`` — dispatch one digest email.
- ``get_pending_approvals`` — applications awaiting review, with
  diff metadata and verification status where recorded.
- ``get_tracker_summary`` — counts by status, response rate,
  follow-up reminders.
- ``ats_fetch`` — fetch a job board from a company ATS feed
  (Tier A adapters via the P1 registry; Tier D is refused by the
  registry's guard, never fetched).

Rules enforced here:

- JSON-schema-style validation of every tool's input: wrong types,
  missing required fields, unknown fields, and out-of-range values
  are rejected with a JSON-RPC ``-32602`` error before any work runs.
- Structured output: every tool returns a plain JSON dict.
- Errors are JSON-RPC errors, never tracebacks: the dispatcher
  catches everything and returns ``{"code", "message"}``.
- No invented data: when the tracker/queue is empty the tools
  return empty results honestly; when a phase package is missing
  the tool returns an error saying so.
- ``ats_fetch`` performs live network I/O (that is its job); every
  other tool is local-only.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from mcp_server.store import (
    RESPONSE_STATUSES,
    PhaseUnavailableError,
    Store,
    days_since,
    import_phase_module,
    today_iso,
)

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

class ToolError(Exception):
    """A tool failure, expressed as a JSON-RPC error (code + message)."""

    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class ValidationError(ToolError):
    """Invalid tool input (-32602)."""

    def __init__(self, message: str):
        super().__init__(-32602, f"Invalid params: {message}")


# ---------------------------------------------------------------------------
# Input validation (JSON-schema-style, stdlib only)
# ---------------------------------------------------------------------------

_TYPE_CHECKS = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
}


def _validate(value, schema: dict, path: str) -> None:
    """Validate ``value`` against a small JSON-schema subset."""
    expected = schema.get("type")
    if expected and not _TYPE_CHECKS[expected](value):
        raise ValidationError(
            f"{path}: expected {expected}, got {type(value).__name__}"
        )
    if expected == "string":
        if "minLength" in schema and len(value) < schema["minLength"]:
            raise ValidationError(
                f"{path}: must be at least {schema['minLength']} characters"
            )
        if "enum" in schema and value not in schema["enum"]:
            raise ValidationError(
                f"{path}: must be one of {sorted(schema['enum'])}, got {value!r}"
            )
        if "pattern" in schema and not re.search(schema["pattern"], value):
            raise ValidationError(f"{path}: does not match {schema['pattern']!r}")
    if expected in ("integer", "number"):
        if "minimum" in schema and value < schema["minimum"]:
            raise ValidationError(f"{path}: must be >= {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            raise ValidationError(f"{path}: must be <= {schema['maximum']}")
    if expected == "array":
        item_schema = schema.get("items")
        if item_schema:
            for i, item in enumerate(value):
                _validate(item, item_schema, f"{path}[{i}]")
    if expected == "object":
        properties = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                raise ValidationError(f"{path}: missing required field {key!r}")
        if schema.get("additionalProperties") is False:
            unknown = sorted(set(value) - set(properties))
            if unknown:
                raise ValidationError(f"{path}: unknown field(s) {unknown}")
        for key, sub_schema in properties.items():
            if key in value:
                _validate(value[key], sub_schema, f"{path}.{key}")


def validate_arguments(tool_name: str, arguments) -> dict:
    """Validate a tools/call ``arguments`` value against the tool schema."""
    tool = TOOLS.get(tool_name)
    if tool is None:
        raise ToolError(-32601, f"Unknown tool: {tool_name!r}")
    if not isinstance(arguments, dict):
        raise ValidationError("arguments must be an object")
    _validate(arguments, tool["inputSchema"], f"{tool_name} arguments")
    return arguments


# ---------------------------------------------------------------------------
# Shared input shapes
# ---------------------------------------------------------------------------

_JOB_SCHEMA = {
    "type": "object",
    "required": ["title", "description"],
    "additionalProperties": False,
    "properties": {
        "title": {"type": "string", "minLength": 1},
        "description": {"type": "string"},
        "company": {"type": "string"},
        "location": {"type": "string"},
        "work_mode": {"type": "string"},
        "url": {"type": "string"},
        "posted_at": {"type": "string"},
        "source": {"type": "string"},
        "salary_raw": {"type": "string"},
    },
}

_PROFILE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "skills": {"type": "array", "items": {"type": "string"}},
        "role_keywords": {"type": "array", "items": {"type": "string"}},
        "seniority": {
            "type": "string",
            "enum": ["intern", "entry", "junior", "mid", "senior", "lead", "principal"],
        },
        "allow_seniority_mismatch": {"type": "boolean"},
        "locations": {"type": "array", "items": {"type": "string"}},
        "work_modes": {"type": "array", "items": {"type": "string"}},
        "salary_min": {"type": "number", "minimum": 0},
        "salary_max": {"type": "number", "minimum": 0},
        "salary_currency": {"type": "string"},
        "evidence_terms": {"type": "array", "items": {"type": "string"}},
    },
}

# Board keys per Tier A adapter (from the P1 adapter contracts).
_ATS_BOARD_REQUIRED = {
    "greenhouse": ["slug"],
    "lever": ["slug"],
    "ashby": ["slug"],
    "smartrecruiters": ["slug"],
    "workable": ["slug"],
    "recruitee": ["slug"],
    "personio": ["slug"],
    "breezy": ["slug"],
    "workday": ["tenant", "shard", "site"],
}


# ---------------------------------------------------------------------------
# Tool context (injectable seams for tests)
# ---------------------------------------------------------------------------

@dataclass
class ToolContext:
    """What a tool run needs: the store, plus test seams.

    ``http_get`` overrides the network fetch for ``ats_fetch`` (tests
    pass a fake; production passes None and the real stdlib client
    runs). ``smtp_class`` overrides smtplib.SMTP for ``send_heartbeat``
    (tests pass a fake; production passes None).
    """

    store: Store = field(default_factory=Store)
    http_get: object = None
    smtp_class: object = None


# ---------------------------------------------------------------------------
# P1 helpers (imported read-only, lazily so a missing phase fails per-tool)
# ---------------------------------------------------------------------------

def _p1_models():
    return import_phase_module("p1", "discovery.models")


def _p1_gate():
    return import_phase_module("p1", "discovery.gate")


def _p1_ranking():
    return import_phase_module("p1", "discovery.ranking")


def _p1_registry():
    return import_phase_module("p1", "discovery.registry")


def _build_posting(job: dict):
    """Build a P1 JobPosting from a validated ``job`` object."""
    models = _p1_models()
    posted_at = None
    date_only = False
    raw = job.get("posted_at") or ""
    if raw:
        try:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
                posted_at = datetime.fromisoformat(raw).replace(tzinfo=timezone.utc)
                date_only = True
            else:
                posted_at = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                if posted_at.tzinfo is None:
                    posted_at = posted_at.replace(tzinfo=timezone.utc)
        except ValueError:
            raise ValidationError(
                f"job.posted_at: not an ISO date/datetime: {raw!r}"
            ) from None
    url = job.get("url") or ""
    lead_id = (
        hashlib.md5(url.encode("utf-8")).hexdigest()[:16]
        if url
        else "manual:" + hashlib.md5(
            f"{job.get('company', '')}|{job['title']}".encode("utf-8")
        ).hexdigest()[:16]
    )
    return models.JobPosting(
        id=lead_id,
        title=job["title"],
        company=job.get("company", ""),
        location=job.get("location", ""),
        work_mode=job.get("work_mode", "unknown"),
        url=url,
        posted_at=posted_at,
        description=job.get("description", ""),
        source=job.get("source", ""),
        salary_raw=job.get("salary_raw", ""),
        date_only=date_only,
    )


def _build_profile(profile_args: dict | None, ctx: ToolContext):
    """Build a P1 UserProfile from tool input (or defaults).

    When no profile is supplied, P1 defaults are used and the result
    says so (``profile_source: "defaults"``) — the fit score is still
    computed, but the caller can see it had no user profile behind it.
    The master resume text (for the semantic dimension) comes from
    the tool input first, then the P0 profile row, else "".
    """
    models = _p1_models()
    profile_args = profile_args or {}
    profile = models.UserProfile(
        skills=profile_args.get("skills") or [],
        role_keywords=profile_args.get("role_keywords") or [],
        seniority=profile_args.get("seniority") or "mid",
        allow_seniority_mismatch=bool(profile_args.get("allow_seniority_mismatch", False)),
        locations=profile_args.get("locations") or [],
        work_modes=profile_args.get("work_modes") or [],
        salary_min=profile_args.get("salary_min"),
        salary_max=profile_args.get("salary_max"),
        salary_currency=profile_args.get("salary_currency") or "USD",
        evidence_terms=profile_args.get("evidence_terms") or [],
    )
    return profile, ("supplied" if profile_args else "defaults")


def _resume_text(args: dict, ctx: ToolContext) -> str:
    if args.get("resume_text"):
        return str(args["resume_text"])
    stored = ctx.store.load_profile()
    return str(stored.get("master_resume_text") or "")


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------

def tool_score_job_fit(args: dict, ctx: ToolContext) -> dict:
    """Score a raw JD against the user profile (P1 ranking.score)."""
    ranking = _p1_ranking()
    posting = _build_posting(args["job"])
    profile, profile_source = _build_profile(args.get("profile"), ctx)
    feedback_delta = float(args.get("feedback_delta") or 0.0)
    result = ranking.score(
        posting,
        profile,
        resume_text=_resume_text(args, ctx),
        feedback_delta=feedback_delta,
    )
    out = asdict(result)
    out["tailor"] = result.tailor
    out["show"] = result.show
    out["profile_source"] = profile_source
    return out


def tool_evaluate_lead_quality(args: dict, ctx: ToolContext) -> dict:
    """Run the deterministic gate (P1 gate.evaluate)."""
    gate = _p1_gate()
    posting = _build_posting(args["job"])
    profile, _ = _build_profile(args.get("profile"), ctx)
    url_checker = None
    if args.get("check_apply_url"):
        url_checker = gate.check_apply_url_full
    result = gate.evaluate(posting, profile=profile, url_checker=url_checker)
    return {
        "lead_id": posting.id,
        "passed": result.passed,
        "ring": result.ring,
        "reasons": list(result.reasons),
        "rejection_reasons": list(result.rejection_reasons),
        "ghost_risk": result.ghost_risk,
        "url_checked": result.url_checked,
    }


def tool_extract_lead_intel(args: dict, ctx: ToolContext) -> dict:
    """Extract company, stack, seniority, red flags (P1 gate helpers)."""
    gate = _p1_gate()
    models = _p1_models()
    posting = _build_posting(args["job"])
    profile_args = args.get("profile") or {}
    skills = [s.strip().lower() for s in (profile_args.get("skills") or []) if s.strip()]
    ranking = _p1_ranking()
    matched = ranking._matched_terms(skills, f"{posting.title}\n{posting.description}") if skills else []
    return {
        "lead_id": posting.id,
        "company": posting.company,
        "title": posting.title,
        "location": posting.location,
        "work_mode": models.normalise_work_mode(posting.work_mode),
        "seniority": gate.title_seniority(posting.title),
        "seniority_mismatch": (
            gate.seniority_mismatch(posting.title, _build_profile(args.get("profile"), ctx)[0])
            if profile_args else None
        ),
        "stack": matched,
        "stack_note": (
            "matched against the supplied profile skills"
            if skills else
            "no profile skills supplied — stack is empty, not guessed"
        ),
        "red_flags": gate.find_red_flags(posting),
        "word_count": posting.words,
        "thin_content": posting.words < gate.THIN_WORD_FLOOR,
        "url": posting.url,
        "source": posting.source,
    }


def tool_send_heartbeat(args: dict, ctx: ToolContext) -> dict:
    """Dispatch one digest email (same code path as heartbeat_cli send)."""
    from heartbeat.heartbeat import HeartbeatConfig, dispatch_digest

    config = HeartbeatConfig.from_env_and_file()
    try:
        result = dispatch_digest(
            store=ctx.store,
            config=config,
            dry_run=bool(args.get("dry_run", False)),
            smtp_class=ctx.smtp_class,
        )
    except Exception as exc:  # noqa: BLE001 — surfaced as a JSON-RPC error
        from heartbeat.heartbeat import HeartbeatError

        if isinstance(exc, HeartbeatError):
            raise ToolError(-32603, str(exc)) from exc
        raise ToolError(-32603, f"send_heartbeat failed: {exc}") from exc
    return result


def tool_get_pending_approvals(args: dict, ctx: ToolContext) -> dict:
    """List applications awaiting review, with diff + verification status."""
    limit = int(args.get("limit", 50))
    pending = ctx.store.pending_approvals()
    total = len(pending)
    pending = pending[:limit]
    unavailable = [
        p["lead_id"] for p in pending
        if not p["diff_available"] or not p["verification_available"]
    ]
    return {
        "pending": pending,
        "count": total,
        "returned": len(pending),
        "note": (
            "Diff / verification metadata come from the tracker JSON "
            "columns when the P2/P3 pipeline stored them; "
            f"{len(unavailable)} of the returned card(s) have no stored "
            "diff or verification record, so those fields are null "
            "(unavailable, never invented)."
            if unavailable else
            "All returned cards carry stored diff and verification metadata."
        ),
    }


def tool_get_tracker_summary(args: dict, ctx: ToolContext) -> dict:
    """Counts by status, response rate, follow-up reminders."""
    from heartbeat.heartbeat import QUIET_REMINDER_DAYS

    rows = ctx.store.tracker_rows()
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.get("status", "")] = counts.get(row.get("status", ""), 0) + 1
    submitted_rows = [r for r in rows if r.get("date_applied")]
    responded_rows = [
        r for r in submitted_rows if r.get("status") in RESPONSE_STATUSES
    ]
    submitted = len(submitted_rows)
    responded = len(responded_rows)
    response_rate = round(responded / submitted, 4) if submitted else None
    quiet = []
    for row in rows:
        if row.get("status") != "Submitted":
            continue
        last = row.get("last_update") or row.get("date_applied") or ""
        days = days_since(last)
        if days is not None and days >= QUIET_REMINDER_DAYS:
            quiet.append(
                {
                    "job_id": row.get("job_id", ""),
                    "company": row.get("company", ""),
                    "title": row.get("position_title", ""),
                    "date_applied": row.get("date_applied", ""),
                    "days_quiet": days,
                }
            )
    quiet.sort(key=lambda item: -item["days_quiet"])
    last = ctx.store.last_heartbeat()
    return {
        "total_tracked": len(rows),
        "counts_by_status": counts,
        "submitted": submitted,
        "responded": responded,
        "response_rate": response_rate,
        "response_rate_definition": (
            "responded (Interview/Offer/Rejected with a date_applied) / "
            "submitted (any row with a date_applied); null when nothing "
            "has been submitted yet"
        ),
        "quiet_follow_ups": len(quiet),
        "quiet_follow_up_items": quiet[:3],
        "quiet_follow_up_note": (
            "7-day quiet window (PRD §11 digest reminder). Follow-up "
            "drafts are a separate 10-day rule (PRD §10)."
        ),
        "last_heartbeat": last,
    }


def tool_ats_fetch(args: dict, ctx: ToolContext) -> dict:
    """Fetch one company board from a Tier A ATS feed (live network)."""
    registry_mod = _p1_registry()
    source = args["source"]
    board = dict(args["board"])
    required = _ATS_BOARD_REQUIRED[source]
    missing = [key for key in required if not board.get(key)]
    if missing:
        raise ValidationError(
            f"board for {source!r} needs {missing}"
        )
    limit = args.get("limit")
    if ctx.http_get is not None:
        # Test seam (and offline use): call the adapter module
        # directly with the injected fetcher, bypassing the registry's
        # health-tracked fetch (same parse, same JobPosting shape).
        module = import_phase_module("p1", f"discovery.{source}")
        try:
            jobs = module.fetch(board, http_get=ctx.http_get)
        except Exception as exc:  # noqa: BLE001 — surfaced as JSON-RPC error
            raise ToolError(-32603, f"ats_fetch {source} failed: {exc}") from exc
    else:
        registry = registry_mod.Registry()
        try:
            registry.register_tier_a(source, boards=[board])
            jobs = registry.fetch_board(source, board)
        except Exception as exc:  # noqa: BLE001 — surfaced as JSON-RPC error
            raise ToolError(-32603, f"ats_fetch {source} failed: {exc}") from exc
    total = len(jobs)
    if limit is not None:
        jobs = jobs[: int(limit)]
    return {
        "source": source,
        "board": {k: v for k, v in board.items() if not k.startswith("_")},
        "count": len(jobs),
        "total_fetched": total,
        "truncated": limit is not None and total > int(limit),
        "jobs": [
            {
                "id": job.id,
                "title": job.title,
                "company": job.company,
                "location": job.location,
                "work_mode": job.work_mode,
                "url": job.url,
                "posted_at": job.posted_at.isoformat() if job.posted_at else None,
                "date_only": job.date_only,
                "source": job.source,
                "salary_raw": job.salary_raw,
                "word_count": job.words,
            }
            for job in jobs
        ],
    }


# ---------------------------------------------------------------------------
# Tool registry + dispatcher
# ---------------------------------------------------------------------------

TOOLS: dict[str, dict] = {
    "score_job_fit": {
        "description": (
            "Score a raw job description against the user profile. "
            "Returns the explainable fit breakdown (role/stack/proof/"
            "seniority/logistics/semantic), hard caps applied, band, and "
            "whether the score clears the tailor bar (76) / show bar (45)."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["job"],
            "additionalProperties": False,
            "properties": {
                "job": _JOB_SCHEMA,
                "profile": _PROFILE_SCHEMA,
                "resume_text": {"type": "string"},
                "feedback_delta": {"type": "number", "minimum": -18, "maximum": 18},
            },
        },
        "handler": tool_score_job_fit,
    },
    "evaluate_lead_quality": {
        "description": (
            "Run the deterministic quality gate on a job posting. "
            "Returns pass/fail, freshness ring, rejection reasons, and "
            "ghost-job risk. No LLM call. Set check_apply_url to live-"
            "check the apply URL (404 / generic-redirect rejection)."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["job"],
            "additionalProperties": False,
            "properties": {
                "job": _JOB_SCHEMA,
                "profile": _PROFILE_SCHEMA,
                "check_apply_url": {"type": "boolean"},
            },
        },
        "handler": tool_evaluate_lead_quality,
    },
    "extract_lead_intel": {
        "description": (
            "Extract company, stack, seniority, and red flags from a job "
            "posting. The stack is matched against the supplied profile "
            "skills only — it is never guessed."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["job"],
            "additionalProperties": False,
            "properties": {
                "job": _JOB_SCHEMA,
                "profile": _PROFILE_SCHEMA,
            },
        },
        "handler": tool_extract_lead_intel,
    },
    "send_heartbeat": {
        "description": (
            "Dispatch one digest email (counts + top 3 actions + "
            "follow-up reminders, never a full report). Set dry_run to "
            "build the digest without sending it."
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "dry_run": {"type": "boolean"},
            },
        },
        "handler": tool_send_heartbeat,
    },
    "get_pending_approvals": {
        "description": (
            "List applications awaiting review, with job summary, fit "
            "breakdown, diff metadata, and verification status where "
            "recorded. Empty when nothing awaits review."
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "limit": {"type": "integer", "minimum": 1, "maximum": 100},
            },
        },
        "handler": tool_get_pending_approvals,
    },
    "get_tracker_summary": {
        "description": (
            "Return counts by status, response rate, and follow-up "
            "reminders (7-day quiet). Empty tracker returns zero counts."
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {},
        },
        "handler": tool_get_tracker_summary,
    },
    "ats_fetch": {
        "description": (
            "Fetch a job board from a company ATS feed (Tier A only: "
            "Greenhouse, Lever, Ashby, Workday, SmartRecruiters, "
            "Workable, Recruitee, Personio, Breezy). Tier D sources are "
            "refused, never fetched."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["source", "board"],
            "additionalProperties": False,
            "properties": {
                "source": {
                    "type": "string",
                    "enum": sorted(_ATS_BOARD_REQUIRED),
                },
                "board": {"type": "object"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 500},
            },
        },
        "handler": tool_ats_fetch,
    },
}


def list_tools() -> list[dict]:
    """Tool definitions for tools/list (name, description, inputSchema)."""
    return [
        {
            "name": name,
            "description": tool["description"],
            "inputSchema": tool["inputSchema"],
        }
        for name, tool in TOOLS.items()
    ]


def call_tool(name: str, arguments, ctx: ToolContext | None = None) -> dict:
    """Validate + run one tool. Returns the structured result dict.

    Raises ToolError (JSON-RPC code + message, never a traceback).
    """
    ctx = ctx or ToolContext()
    args = validate_arguments(name, arguments)
    handler = TOOLS[name]["handler"]
    try:
        return handler(args, ctx)
    except ToolError:
        raise
    except PhaseUnavailableError as exc:
        raise ToolError(-32603, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 — no traceback to the client
        raise ToolError(-32603, f"{name} failed: {exc}") from exc
