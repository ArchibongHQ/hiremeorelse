"""Validate the employer seed-list candidates against their live feeds.

Reads ``data/seed_candidates.json`` (one entry per candidate board), probes
each board through the repo's Tier A adapters, and writes:

- ``data/seed_employers.json`` — validated boards only, in the format
  ``registry.load_seed_list()`` accepts (``{source, board, top50}``).
  The 50 boards with the most open roles are marked ``top50`` (the
  scheduler runs those 2-4x/day); the ranking uses the dataset's
  open-jobs count where available, else the live probe count.
- ``docs/seed-list-validation.json`` — one result row per candidate.
- ``docs/seed-list-validation.md`` — human-readable report.

Status taxonomy (a board that does not resolve is reported, never re-guessed):
- ``validated`` — live feed, >= 1 job parsed through the repo adapter.
- ``valid-empty`` — live feed, 0 jobs (real board, no open roles right now).
  Included in the seed list; the scheduler re-checks it on cadence.
- ``unvalidated`` — the board does not resolve (404 / bad payload / DNS).
  Not in the seed list.
- ``empty-unvalidated`` — SmartRecruiters only: unknown companies return
  200 + an empty list, so an empty response cannot be told apart from an
  unknown company. Not in the seed list.
- ``adapter-blocked`` — the feed is live (confirmed by a raw probe) but
  the repo adapter cannot fetch it (see the ``note``). Not in the seed
  list until the adapter is fixed.
- ``oversize`` — the feed is live but the payload exceeds the repo HTTP
  client's 10 MB cap, so the adapter raises. Not in the seed list.
- ``error`` — transient failure (timeout / 5xx after retries). Not in
  the seed list; re-probe before adding.

Usage (from the repo root):

    python3 scripts/validate_seed_list.py [--workers N] [--limit N]
    python3 scripts/validate_seed_list.py --candidates data/seed_candidates.json

No secrets, no auth: Tier A feeds are public, no-key endpoints.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from discovery import (  # noqa: E402
    ashby, breezy, greenhouse, lever, personio, smartrecruiters, workable,
    workday,
)
from discovery.http_client import (  # noqa: E402
    DEFAULT_USER_AGENT, FetchError, http_get,
)

TOP50_COUNT = 50
BIG_FETCH_CAP = 25_000_000  # bytes; counting-only fetch for oversize boards


# ---------------------------------------------------------------- probes
def _count_big_board(url: str) -> int | None:
    """Count jobs on a board whose payload exceeds the repo client cap.

    Counting-only: fetch with a larger cap and count the list length
    without running the adapter parser.
    """
    req = urllib.request.Request(url, headers={"User-Agent": DEFAULT_USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = resp.read(BIG_FETCH_CAP + 1)
    except Exception:  # noqa: BLE001 — counting is best-effort
        return None
    try:
        payload = json.loads(body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    if isinstance(payload, list):
        return len(payload)
    if isinstance(payload, dict):
        for key in ("jobs", "content", "offers", "jobPostings"):
            if isinstance(payload.get(key), list):
                return len(payload[key])
    return None


def _raw_json_count(url: str) -> tuple[int | None, str | None]:
    """GET a JSON feed URL and count its jobs. Returns (count, error)."""
    try:
        raw = http_get(url)
    except Exception as exc:  # noqa: BLE001 — caller records the error
        return None, f"{type(exc).__name__}: {exc}"
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        return None, f"invalid JSON: {exc}"
    if isinstance(payload, list):
        return len(payload), None
    if isinstance(payload, dict):
        for key in ("jobs", "content", "offers"):
            if isinstance(payload.get(key), list):
                return len(payload[key]), None
    return None, "unexpected payload shape"


def _probe_recruitee(board: dict) -> dict:
    """Recruitee: the repo adapter crashes on real payloads (``remote`` is
    a bool; ``normalise_work_mode`` calls ``.strip()`` on it), so probe
    the feed raw and report the adapter as blocked.
    """
    url = f"https://{board['slug']}.recruitee.com/api/offers/"
    count, error = _raw_json_count(url)
    if error:
        return {"status": "unvalidated", "jobs": 0, "note": error}
    if count == 0:
        return {"status": "valid-empty", "jobs": 0,
                "note": "feed live, 0 offers; adapter-blocked (bool remote crash)"}
    return {"status": "adapter-blocked", "jobs": count,
            "note": "feed live with %d offers; repo adapter crashes on "
                    "bool `remote` (normalise_work_mode .strip())" % count}


def _probe_workday(board: dict) -> dict:
    """Workday: one page through the adapter, plus the live ``total`` from
    a limit-1 raw POST (the adapter does not surface the total)."""
    jobs = workday.fetch(board, max_pages=1)
    total = None
    url = workday.URL_TEMPLATE.format(
        tenant=board["tenant"], shard=board["shard"], site=board["site"])
    body = json.dumps({"appliedFacets": {}, "limit": 1, "offset": 0,
                       "searchText": ""}).encode("utf-8")
    try:
        raw = http_get(url, headers={"Content-Type": "application/json",
                                     "Accept": "application/json"},
                       data=body, method="POST")
        total = json.loads(raw.decode("utf-8")).get("total")
    except Exception:  # noqa: BLE001 — total is supplementary
        total = None
    if total == 0 or (total is None and not jobs):
        return {"status": "valid-empty", "jobs": 0, "total": total,
                "note": "site resolves, no open roles"}
    return {"status": "validated", "jobs": len(jobs), "total": total,
            "note": ""}


def _probe_smartrecruiters(board: dict) -> dict:
    jobs = smartrecruiters.fetch(board, max_results=1)
    if not jobs:
        # Unknown companies also return 200 + empty: cannot distinguish.
        return {"status": "empty-unvalidated", "jobs": 0,
                "note": "200 + empty list; unknown companies look identical"}
    url = (f"https://api.smartrecruiters.com/v1/companies/"
           f"{board['slug']}/postings?limit=1&offset=0")
    count, _ = _raw_json_count(url)
    return {"status": "validated", "jobs": len(jobs),
            "total": count, "note": ""}


def _probe_with_eu_fallback(source: str, board: dict) -> dict:
    """Greenhouse / Lever: retry on the EU host when the US host 404s.

    Note: from this environment the EU host closes connections outright
    (empty reply), so an EU retry that fails is reported as an
    unvalidated US 404 with the EU limitation noted — the EU error must
    not mask the definitive US 404.
    """
    module = greenhouse if source == "greenhouse" else lever
    kwargs = {} if source == "greenhouse" else {"limit": 1}
    try:
        jobs = module.fetch(board, **kwargs)
    except FetchError as exc:
        if "404" not in str(exc):
            raise
        eu_board = dict(board, region="eu")
        try:
            jobs = module.fetch(eu_board, **kwargs)
        except Exception as eu_exc:  # noqa: BLE001 — EU host may be unreachable
            return {"status": "unvalidated", "jobs": 0, "board": board,
                    "note": "404 on US host; EU host unreachable from this "
                            f"environment ({type(eu_exc).__name__}) — "
                            "an EU-hosted board could not be checked"}
        board = eu_board
    if not jobs:
        return {"status": "valid-empty", "jobs": 0, "board": board,
                "note": "board resolves, no open roles"}
    return {"status": "validated", "jobs": len(jobs), "board": board,
            "note": ""}


def _probe_breezy(board: dict) -> dict:
    """Breezy: the repo adapter crashes on real payloads (``location`` is
    a dict, ``company`` is a dict, the title is ``name`` — the parser
    assumes strings and ``position``), so probe the feed raw and report
    the adapter as blocked.
    """
    url = f"https://{board['slug']}.breezy.hr/json"
    count, error = _raw_json_count(url)
    if error:
        return {"status": "unvalidated", "jobs": 0, "note": error}
    if count == 0:
        return {"status": "valid-empty", "jobs": 0,
                "note": "feed live, 0 jobs; adapter-blocked on any real "
                        "payload (dict location/company, title in `name`)"}
    return {"status": "adapter-blocked", "jobs": count,
            "note": "feed live with %d jobs; repo adapter crashes on real "
                    "payloads (location/company are dicts, title is `name`, "
                    "not `position`)" % count}


def _probe(board: dict, source: str) -> dict:
    """Probe one candidate board. Returns a result dict (no exceptions)."""
    started = time.monotonic()
    try:
        if source == "workday":
            result = _probe_workday(board)
        elif source == "recruitee":
            result = _probe_recruitee(board)
        elif source == "smartrecruiters":
            result = _probe_smartrecruiters(board)
        elif source in ("greenhouse", "lever"):
            result = _probe_with_eu_fallback(source, board)
        elif source == "ashby":
            # "kraken.com": the repo board-field validator rejects ".".
            if "." in board.get("slug", ""):
                url = ashby.BASE_URL.format(slug=board["slug"])
                count, error = _raw_json_count(url)
                if error:
                    result = {"status": "unvalidated", "jobs": 0, "note": error}
                elif count == 0:
                    result = {"status": "valid-empty", "jobs": 0,
                              "note": "feed live, 0 jobs; adapter-blocked "
                                      "(validator rejects '.' in slug)"}
                else:
                    result = {"status": "adapter-blocked", "jobs": count,
                              "note": "feed live with %d jobs; repo board-field "
                                      "validator rejects '.' in slug" % count}
            else:
                jobs = ashby.fetch(board)
                result = {"status": "validated" if jobs else "valid-empty",
                          "jobs": len(jobs), "note": ""}
        elif source == "workable":
            jobs = workable.fetch(board)
            result = {"status": "validated" if jobs else "valid-empty",
                      "jobs": len(jobs), "note": ""}
        elif source == "personio":
            jobs = personio.fetch(board)
            result = {"status": "validated" if jobs else "valid-empty",
                      "jobs": len(jobs), "note": ""}
        elif source == "breezy":
            result = _probe_breezy(board)
        else:
            result = {"status": "error", "jobs": 0,
                      "note": f"unknown source {source!r}"}
    except FetchError as exc:
        message = str(exc)
        if "over 10485760 bytes" in message:
            # Feed is live; the repo client cap blocks the full fetch.
            url = None
            if source == "ashby":
                url = ashby.BASE_URL.format(slug=board.get("slug", ""))
            elif source == "greenhouse":
                url = greenhouse.BASE_URL.format(slug=board.get("slug", ""))
            count = _count_big_board(url) if url else None
            result = {"status": "oversize", "jobs": count or 0,
                      "note": "feed live (%s jobs counted); payload exceeds "
                              "repo HTTP client 10 MB cap" % (count if count is not None else "?")}
        elif "404" in message or "not found" in message.lower():
            result = {"status": "unvalidated", "jobs": 0, "note": message[:160]}
        elif "422" in message:
            # Workday: the tenant/site triple is rejected — the triple is
            # wrong or the site moved. Deterministic, not transient.
            result = {"status": "unvalidated", "jobs": 0,
                      "note": message[:160] + " (triple rejected — wrong site?)"}
        elif "429" in message:
            result = {"status": "error", "jobs": 0,
                      "note": "rate-limited after retries: " + message[:120]}
        else:
            result = {"status": "error", "jobs": 0, "note": message[:160]}
    except Exception as exc:  # noqa: BLE001 — probe must never crash the run
        result = {"status": "error", "jobs": 0,
                  "note": f"{type(exc).__name__}: {str(exc)[:160]}"}
    result["seconds"] = round(time.monotonic() - started, 2)
    if "board" in result:
        board = result.pop("board")
    result["board"] = board
    return result


# ---------------------------------------------------------------- outputs
def build_seed(results: list[dict]) -> list[dict]:
    """Validated + valid-empty boards, top-50 marked by open-role count."""
    usable = [r for r in results if r["status"] in ("validated", "valid-empty")]

    def rank_key(row: dict) -> tuple[int, str, str]:
        count = row.get("csv_open_jobs")
        if count is None:
            count = row.get("total") or row["jobs"]
        return (-int(count or 0), row["source"], json.dumps(row["board"], sort_keys=True))

    ranked = sorted(usable, key=rank_key)
    top50_ids = {id(r) for r in ranked[:TOP50_COUNT]}
    seed = []
    for row in usable:
        board = {k: v for k, v in row["board"].items()}
        seed.append({"source": row["source"], "board": board,
                     "top50": id(row) in top50_ids})
    seed.sort(key=lambda e: (e["source"], json.dumps(e["board"], sort_keys=True)))
    return seed


def write_report_md(path: Path, results: list[dict], seed: list[dict],
                    generated_at: str) -> None:
    from collections import Counter
    by_source_status = Counter((r["source"], r["status"]) for r in results)
    by_status = Counter(r["status"] for r in results)
    seed_keys = {(e["source"], e["board"].get("slug") or e["board"].get("tenant"))
                 for e in seed}
    roles = 0
    for row in results:
        key = (row["source"], row["board"].get("slug") or row["board"].get("tenant"))
        if key not in seed_keys:
            continue
        count = row.get("csv_open_jobs")
        if count is None:
            count = row.get("total") or row["jobs"]
        roles += int(count or 0)
    lines = [
        "# Seed-list validation report",
        "",
        f"Generated: {generated_at} (Africa/Lagos).",
        f"Candidates probed: {len(results)}. Seed list: {len(seed)} boards "
        f"({sum(1 for e in seed if e['top50'])} top-50).",
        f"Estimated open roles covered: ~{roles:,} (dataset snapshot counts "
        "where available, else live probe counts/totals — an estimate, not "
        "a live census).",
        "",
        "## Summary by status",
        "",
        "| Status | Count | Meaning |",
        "|---|---|---|",
    ]
    meanings = {
        "validated": "live feed, >= 1 job via the repo adapter",
        "valid-empty": "live feed, 0 jobs right now (kept in the seed list)",
        "unvalidated": "board does not resolve (404 / bad payload / DNS)",
        "empty-unvalidated": "SmartRecruiters 200 + empty — unknown looks identical",
        "adapter-blocked": "feed live, repo adapter cannot fetch it (see note)",
        "oversize": "feed live, payload exceeds the repo 10 MB client cap",
        "error": "transient failure (timeout / 5xx); re-probe before adding",
    }
    for status, count in sorted(by_status.items()):
        lines.append(f"| {status} | {count} | {meanings.get(status, '')} |")
    lines += [
        "",
        "## Summary by source",
        "",
        "| Source | validated | valid-empty | unvalidated | empty-unv. | adapter-blocked | oversize | error |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for source in sorted({r["source"] for r in results}):
        c = lambda s: by_source_status.get((source, s), 0)  # noqa: E731
        lines.append(f"| {source} | {c('validated')} | {c('valid-empty')} | "
                     f"{c('unvalidated')} | {c('empty-unvalidated')} | "
                     f"{c('adapter-blocked')} | {c('oversize')} | {c('error')} |")
    lines += [
        "",
        "## Method",
        "",
        "- Candidates: top-40 boards per platform by open jobs from the "
        "storesignalhq/ats-job-boards directory (CC BY 4.0, snapshot "
        "2026-12-04), plus curated employer names resolved against it, "
        "plus Workday triples from the public ApplyPilot employer registry "
        "and live myworkdayjobs.com job URLs, plus a small manual list "
        "(see `data/seed_candidates.json`, `provenance` per entry).",
        "- Each board was probed live through the repo's Tier A adapter "
        "(Greenhouse / Lever with an EU-host retry on 404; Workday one page "
        "plus a limit-1 total; SmartRecruiters one page; Recruitee, Breezy "
        "and Ashby dotted slugs by raw probe because the repo adapter cannot "
        "fetch them — see Blockers).",
        "- A board that did not resolve is reported as unvalidated, never "
        "re-guessed under another slug.",
        "- `top50` marks the 50 seed boards with the most open roles "
        "(dataset count where available, else live probe count).",
        "",
        "## Blockers (boards validated at the feed level but NOT shippable)",
        "",
    ]
    blocked = [r for r in results if r["status"] in ("adapter-blocked", "oversize")]
    if blocked:
        for row in blocked:
            slug = row["board"].get("slug") or row["board"].get("tenant")
            lines.append(f"- **{row['board'].get('company', slug)}** "
                         f"({row['source']}/{slug}): {row['status']} — {row['note']}")
    else:
        lines.append("None.")
    lines += [
        "",
        "## Per-board results",
        "",
        "| Company | Source | Board | Status | Jobs seen | Dataset jobs | Seconds | Note |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in sorted(results, key=lambda r: (r["source"], str(r["board"].get("company", "")))):
        board = row["board"]
        slug = board.get("slug") or f"{board.get('tenant')}/{board.get('site')}"
        lines.append(f"| {board.get('company', '')} | {row['source']} | {slug} | "
                     f"{row['status']} | {row['jobs']} | "
                     f"{row.get('csv_open_jobs', '')} | {row['seconds']} | "
                     f"{row['note'][:100]} |")
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidates", default=str(ROOT / "data" / "seed_candidates.json"))
    parser.add_argument("--seed-out", default=str(ROOT / "data" / "seed_employers.json"))
    parser.add_argument("--report-json", default=str(ROOT / "docs" / "seed-list-validation.json"))
    parser.add_argument("--report-md", default=str(ROOT / "docs" / "seed-list-validation.md"))
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--limit", type=int, default=0, help="probe only the first N candidates (smoke test)")
    args = parser.parse_args()

    candidates = json.loads(Path(args.candidates).read_text())
    if args.limit:
        candidates = candidates[:args.limit]
    print(f"probing {len(candidates)} candidates with {args.workers} workers ...")

    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(_probe, c["board"], c["source"]): c for c in candidates}
        done = 0
        for future in as_completed(futures):
            cand = futures[future]
            row = future.result()
            row = {"source": cand["source"], "board": row.pop("board"),
                   "provenance": cand.get("provenance", ""),
                   "csv_open_jobs": cand.get("csv_open_jobs"),
                   **row}
            results.append(row)
            done += 1
            if done % 50 == 0:
                print(f"  {done}/{len(candidates)} done")

    results.sort(key=lambda r: (r["source"], str(r["board"].get("company", ""))))
    seed = build_seed(results)

    from datetime import datetime, timezone
    try:
        from zoneinfo import ZoneInfo
        now = datetime.now(ZoneInfo("Africa/Lagos")).strftime("%Y-%m-%d %H:%M %Z")
    except Exception:  # noqa: BLE001
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    Path(args.seed_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.seed_out).write_text(
        json.dumps(seed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    Path(args.report_json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.report_json).write_text(
        json.dumps({"generated_at": now, "results": results},
                   indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    write_report_md(Path(args.report_md), results, seed, now)

    from collections import Counter
    print("seed list:", len(seed), "boards;",
          sum(1 for e in seed if e["top50"]), "top-50")
    print("by status:", dict(Counter(r["status"] for r in results)))
    print("wrote", args.seed_out, "|", args.report_json, "|", args.report_md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
