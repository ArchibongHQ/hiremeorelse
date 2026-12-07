"""Employer seed-list registry + adapter health (PRD section 5, R14).

Two registries in one module:

1. **Adapter registry** — one entry per source: the fetch callable, its
   tier, and the boards (employer slugs) it serves. Tier A yields
   nothing without the employer seed list (~500 employers ≈ 100–300k
   roles), so the seed list is the critical dependency.
2. **Health log** — every fetch is timed and logged (JSONL). An adapter
   is marked ``degraded`` after ``DEGRADED_AFTER`` consecutive
   failures (default 3) and stays degraded until a fetch succeeds
   again. Degraded adapters are still attempted on their normal
   cadence (the scheduler decides), but the Sources UI can show them
   as unhealthy and the log explains why.

Tier D sources can never be registered: :func:`register` calls the
Tier D guard (:mod:`discovery.linkout`) and raises
:class:`discovery.linkout.TierDGuardError`.
"""

from __future__ import annotations

import importlib
import json
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from discovery.http_client import FetchError
from discovery.linkout import TierDGuardError, guard
from discovery.models import JobPosting, utcnow

DEGRADED_AFTER = 3

# Tier A adapter module names, importable as ``discovery.<name>``.
TIER_A_MODULES = (
    "greenhouse", "lever", "ashby", "workday", "smartrecruiters",
    "workable", "recruitee", "personio", "breezy",
)
# Tier B feed sources (RSS/Atom + HN + JSearch) — registered by the
# scheduler with their own fetch callables, not by module import.
TIER_B_SOURCES = ("rss", "hackernews", "jsearch")


@dataclass
class AdapterEntry:
    """One registered source adapter."""

    name: str
    tier: str                       # "A" | "B" | "linkout"
    fetch: Callable[[dict], list[JobPosting]]
    boards: list[dict] = field(default_factory=list)
    consecutive_failures: int = 0
    last_success: datetime | None = None
    last_error: str = ""

    @property
    def degraded(self) -> bool:
        return self.consecutive_failures >= DEGRADED_AFTER

    @property
    def status(self) -> str:
        return "degraded" if self.degraded else "healthy"


def load_adapter_module(name: str):
    """Import a Tier A adapter module (``discovery.<name>``)."""
    return importlib.import_module(f"discovery.{name}")


def load_seed_list(path: str | Path) -> list[dict]:
    """Load the employer seed list from a JSON file.

    Format: a list of ``{"source": "greenhouse", "board": {...},
    "top50": true}`` entries. ``top50`` marks the top-50 employers,
    which the scheduler runs 2–4x/day. See ``seed_list.example.json``.
    """
    data = json.loads(Path(path).read_text())
    if not isinstance(data, list):
        raise ValueError(f"seed list {path} must be a JSON array")
    entries = []
    for entry in data:
        if not isinstance(entry, dict) or "source" not in entry or "board" not in entry:
            raise ValueError(f"bad seed-list entry (needs source + board): {entry!r}")
        entries.append({
            "source": str(entry["source"]),
            "board": dict(entry["board"]),
            "top50": bool(entry.get("top50", False)),
        })
    return entries


class Registry:
    """Per-source adapter registry with health tracking."""

    def __init__(self, health_log_path: str | Path | None = None):
        self._adapters: dict[str, AdapterEntry] = {}
        self._health_log = Path(health_log_path) if health_log_path else None

    # -- registration ---------------------------------------------------
    def register(self, name: str, tier: str,
                 fetch: Callable[[dict], list[JobPosting]],
                 boards: list[dict] | None = None) -> AdapterEntry:
        """Register an adapter. Tier D sources are refused outright."""
        guard(name)  # raises TierDGuardError for Tier D / link-out-only
        entry = AdapterEntry(
            name=name, tier=tier, fetch=fetch, boards=list(boards or []))
        self._adapters[name] = entry
        return entry

    def register_tier_a(self, name: str, boards: list[dict] | None = None) -> AdapterEntry:
        """Register a Tier A adapter by module name (its ``fetch``)."""
        if name not in TIER_A_MODULES:
            raise ValueError(f"unknown Tier A adapter: {name!r}")
        module = load_adapter_module(name)
        return self.register(name, "A", module.fetch, boards)

    def register_seed_list(self, path: str | Path) -> int:
        """Register every board in a seed list. Returns entries added."""
        added = 0
        for entry in load_seed_list(path):
            name = entry["source"]
            if name in TIER_A_MODULES and name not in self._adapters:
                self.register_tier_a(name)
            elif name not in self._adapters:
                raise ValueError(
                    f"seed list source {name!r} has no registered adapter — "
                    "register it first (Tier B feeds register their own fetch)")
            self._adapters[name].boards.append(entry["board"])
            # Mark top-50 boards on the board dict for the scheduler.
            self._adapters[name].boards[-1]["_top50"] = entry["top50"]
            added += 1
        return added

    # -- lookup ---------------------------------------------------------
    def get(self, name: str) -> AdapterEntry | None:
        return self._adapters.get(name)

    def adapters(self) -> list[AdapterEntry]:
        return list(self._adapters.values())

    def degraded_adapters(self) -> list[AdapterEntry]:
        return [a for a in self._adapters.values() if a.degraded]

    def all_boards(self) -> list[tuple[str, dict]]:
        """Every (source, board) pair, for the scheduler."""
        pairs = []
        for entry in self._adapters.values():
            for board in entry.boards:
                pairs.append((entry.name, board))
        return pairs

    # -- health-tracked fetch -------------------------------------------
    def fetch_board(self, source: str, board: dict) -> list[JobPosting]:
        """Fetch one board, tracking health. Raises on failure (the
        scheduler catches and logs it); success resets the failure count.
        """
        entry = self._adapters.get(source)
        if entry is None:
            raise FetchError(f"no adapter registered for source {source!r}")
        started = time.monotonic()
        try:
            jobs = entry.fetch(board)
        except Exception as exc:  # noqa: BLE001 — health must record everything
            entry.consecutive_failures += 1
            entry.last_error = str(exc)
            self._log_health(source, board, ok=False,
                             seconds=time.monotonic() - started,
                             error=str(exc), jobs=0)
            raise
        entry.consecutive_failures = 0
        entry.last_error = ""
        entry.last_success = utcnow()
        self._log_health(source, board, ok=True,
                         seconds=time.monotonic() - started,
                         error="", jobs=len(jobs))
        return jobs

    def health_report(self) -> list[dict]:
        """One health row per adapter (for the Sources UI)."""
        return [{
            "source": entry.name,
            "tier": entry.tier,
            "status": entry.status,
            "boards": len(entry.boards),
            "consecutive_failures": entry.consecutive_failures,
            "last_success": entry.last_success.isoformat() if entry.last_success else None,
            "last_error": entry.last_error,
        } for entry in self._adapters.values()]

    def _log_health(self, source: str, board: dict, ok: bool, seconds: float,
                    error: str, jobs: int) -> None:
        if self._health_log is None:
            return
        record = {
            "at": utcnow().isoformat(),
            "source": source,
            "board": {k: v for k, v in board.items() if not k.startswith("_")},
            "ok": ok,
            "seconds": round(seconds, 3),
            "jobs": jobs,
            "error": error,
        }
        self._health_log.parent.mkdir(parents=True, exist_ok=True)
        with self._health_log.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
