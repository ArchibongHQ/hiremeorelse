# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 3 live proof. AGPL-3.0.
"""Live apply-URL check (read-only, no browser, no application).

For every real apply URL in ``live_proof/fixtures/`` (Ashby 20, Lever 4,
Greenhouse 10 + their company-site absolute URLs) this script:

1. GETs the URL with a browser User-Agent and records the HTTP status,
   the redirect chain, and the FINAL url after redirects.
2. Runs the engine's SSRF guard (:func:`approval.submission.is_allowed_apply_url`)
   on the requested URL AND on the final URL — the engine re-checks
   after navigation, so a 302 off the allowlist must be caught here.
3. Runs the engine's tier + routing (:func:`approval.submission.tier_for_source`,
   :meth:`approval.submission.SubmissionEngine.route`) so the report
   shows what the engine would DO with each URL (automate / handoff /
   email), not just whether the host is allowlisted.
4. Runs the same guard over negative controls (LinkedIn, Indeed, http,
   localhost, IP literal, non-standard port, userinfo) to prove the
   guard refuses what it must refuse.

Writes ``live_proof/results/apply_urls_<date>.json`` and the matching
``.md`` table. Exit code 0 means the check ran to completion — a URL
that fails to resolve or is refused is a RESULT in the table, not a
script failure. Run from the repo root::

    python live_proof/check_apply_urls.py
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from approval.submission import (  # noqa: E402
    SubmissionEngine,
    SubmissionRequest,
    is_allowed_apply_url,
    tier_for_source,
)

ROOT = Path(__file__).resolve().parent
FIXTURES = ROOT / "fixtures"
RESULTS = ROOT / "results"
UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"
)

# Negative controls: URLs the guard MUST refuse (LinkedIn/Indeed are
# never automated; the rest fail the SSRF rules).
NEGATIVE_CONTROLS = [
    ("http-scheme", "http://jobs.ashbyhq.com/openai/123/application", "ashby"),
    ("linkedin", "https://www.linkedin.com/jobs/view/1234567890", "linkedin"),
    ("indeed", "https://www.indeed.com/viewjob?jk=abcdef0123456789", "indeed"),
    ("localhost", "https://localhost/apply", "ashby"),
    ("ip-literal", "https://127.0.0.1/apply", "ashby"),
    ("nonstandard-port", "https://boards.greenhouse.io:8443/stripe/jobs/1", "greenhouse"),
    ("userinfo", "https://user:pass@jobs.lever.co/spotify/abc/apply", "lever"),
    ("unknown-host", "https://evil.example.com/apply", "ashby"),
]

ENGINE = SubmissionEngine()  # default flags: L1, Ashby gate closed


class _ChainRecorder(urllib.request.HTTPRedirectHandler):
    """Records each redirect hop (urllib otherwise hides the chain)."""

    def __init__(self) -> None:
        super().__init__()
        self.chain: list[str] = []

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.chain.append(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def resolve(url: str) -> dict:
    """GET the URL (redirects followed) and report what happened."""
    started = time.monotonic()
    recorder = _ChainRecorder()
    opener = urllib.request.build_opener(recorder)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with opener.open(req, timeout=30) as resp:
            # Drain a bounded prefix so the connection closes cleanly;
            # the body itself is not needed (read-only status check).
            resp.read(4096)
            return {
                "http_status": resp.status,
                "final_url": resp.geturl(),
                "redirects": list(recorder.chain),
                "content_type": resp.headers.get("content-type", ""),
                "elapsed_ms": round((time.monotonic() - started) * 1000),
                "error": "",
            }
    except urllib.error.HTTPError as exc:
        return {
            "http_status": exc.code,
            "final_url": exc.geturl(),
            "redirects": list(recorder.chain),
            "content_type": "",
            "elapsed_ms": round((time.monotonic() - started) * 1000),
            "error": f"HTTPError {exc.code}",
        }
    except Exception as exc:  # URLError, timeout, SSL, ...
        return {
            "http_status": None,
            "final_url": "",
            "redirects": list(recorder.chain),
            "content_type": "",
            "elapsed_ms": round((time.monotonic() - started) * 1000),
            "error": f"{type(exc).__name__}: {exc}",
        }


def check_one(url: str, source: str, label: str) -> dict:
    """One URL: resolve it, then classify it with the engine."""
    resolved = resolve(url)
    allowed_req, reason_req = is_allowed_apply_url(url)
    final_url = resolved["final_url"] or url
    allowed_fin, reason_fin = is_allowed_apply_url(final_url)
    request = SubmissionRequest(lead_id="live-check", apply_url=url, source=source)
    return {
        "label": label,
        "source": source,
        "tier": tier_for_source(source),
        "engine_route": ENGINE.route(request),
        "requested_url": url,
        "guard_requested": {"allowed": allowed_req, "reason": reason_req},
        "guard_final": {"allowed": allowed_fin, "reason": reason_fin},
        **resolved,
    }


def load_pool(name: str) -> list[dict]:
    return json.loads((FIXTURES / name).read_text())["forms"]


def main() -> int:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    rows: list[dict] = []

    for form in load_pool("ashby_matrix_pool.json"):
        rows.append(check_one(form["apply_url"], "ashby",
                              f"ashby #{form['form_no']} {form['company']}: {form['title']}"))
    for form in load_pool("lever_pool.json"):
        rows.append(check_one(form["apply_url"], "lever",
                              f"lever {form['company']}: {form['title']}"))
    for form in load_pool("greenhouse_pool.json"):
        rows.append(check_one(form["boards_url"], "greenhouse",
                              f"greenhouse boards {form['company']}: {form['title']}"))
        rows.append(check_one(form["absolute_url"], "greenhouse",
                              f"greenhouse absolute_url {form['company']}: {form['title']}"))
    for label, url, source in NEGATIVE_CONTROLS:
        rows.append(check_one(url, source, f"control: {label}"))

    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    json_path = RESULTS / f"apply_urls_{today}.json"
    json_path.write_text(json.dumps(
        {"checked_at_utc": stamp, "rows": rows}, indent=2))
    md_path = RESULTS / f"apply_urls_{today}.md"
    md_path.write_text(render_markdown(stamp, rows))
    print(f"checked {len(rows)} URLs -> {json_path} + {md_path}")
    for row in rows:
        status = row["http_status"] if row["http_status"] is not None else "ERR"
        print(f"  [{status}] guard_req={row['guard_requested']['allowed']} "
              f"guard_fin={row['guard_final']['allowed']} route={row['engine_route']} "
              f"{row['label'][:80]}")
    return 0


def render_markdown(stamp: str, rows: list[dict]) -> str:
    lines = [
        f"# Live apply-URL check — {stamp}",
        "",
        "Read-only GET of every real apply URL in the live-proof fixtures, "
        "classified by the engine's SSRF guard (requested URL and final URL "
        "after redirects) and tier/router.",
        "",
        "| # | URL | HTTP | Final host | Guard (req) | Guard (final) | Tier | Route |",
        "|---|-----|------|------------|-------------|---------------|------|-------|",
    ]
    for i, row in enumerate(rows, 1):
        status = row["http_status"] if row["http_status"] is not None else "ERR"
        final_host = ""
        if row["final_url"]:
            from urllib.parse import urlparse

            final_host = urlparse(row["final_url"]).hostname or ""
        lines.append(
            f"| {i} | {row['label']} | {status} | {final_host} | "
            f"{row['guard_requested']['allowed']} | {row['guard_final']['allowed']} | "
            f"{row['tier']} | {row['engine_route']} |"
        )
    lines += ["",
              "Guard `False` on the REQUESTED url means the engine refuses "
              "before any browser launches. Guard `False` on the FINAL url "
              "means the engine would refuse after navigation (the "
              "post-redirect re-check): the page loads for a human, but the "
              "engine will not fill or submit it.",
              "Route `handoff` for Ashby is the closed test-matrix gate "
              "(expected until the matrix passes). Route is the tier "
              "decision only — it never overrides a refused guard.",
              "Note the Greenhouse pattern: `boards.greenhouse.io` job URLs "
              "302 to the company's own career site for embedded-board "
              "companies, so the post-navigation guard refuses them. The "
              "engine must be fed a Greenhouse-hosted apply URL that stays "
              "on an allowlisted host (or the guard design must change)."]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
