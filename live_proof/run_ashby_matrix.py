# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 3 live proof. AGPL-3.0.
"""Ashby 20-form test matrix (PRD §9 R9; Plan §9).

Loads each of the 20 real Ashby application forms in
``live_proof/fixtures/ashby_matrix_pool.json`` (2 forms x 10 companies,
from the public Ashby posting API) in a real headless Chromium and
records, per form:

- whether the page loaded, and how long it took;
- whether a CAPTCHA / bot challenge is present (hCaptcha, Turnstile,
  reCAPTCHA — detection only, never solved);
- the form inventory: inputs by type, file inputs (resume upload),
  textareas, selects, custom questions, submit-button label;
- whether the form has the shape automation needs: a file input, at
  least one fillable field, a submit button, and no CAPTCHA.

READ-ONLY. Nothing is filled, nothing is clicked, nothing is submitted.
No real application is ever created. The run only looks at the form.

The matrix does NOT open the Ashby automation gate by itself: the gate
opens only when a human reviews this report and calls
``open_ashby_gate(flags, forms_tested)``. The summary counts how many
forms have the automatable shape — that count is the evidence for the
gate decision, not the decision.

Writes ``live_proof/results/ashby_matrix_<date>.json`` and the matching
``.md`` table. Run from the repo root::

    python live_proof/run_ashby_matrix.py
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from approval.live_driver import PlaywrightDriver  # noqa: E402
from approval.submission import CaptchaDetected  # noqa: E402

ROOT = Path(__file__).resolve().parent
FIXTURES = ROOT / "fixtures"
RESULTS = ROOT / "results"
POLITE_DELAY_SECONDS = 2.0


def automatable_shape(inv: dict) -> tuple[bool, str]:
    """Does this form have the shape automation needs?"""
    # Ashby's React forms have no literal <form> element — their inputs
    # live in divs. "Form present" means a form's worth of controls is
    # in the DOM (see live_driver.inspect_form: controls_present).
    if not inv["controls_present"]:
        return False, "no form controls in the DOM"
    if inv["captcha"]:
        return False, f"CAPTCHA present ({inv['captcha']})"
    if inv["file_inputs"] < 1:
        return False, "no resume file input"
    fillable = sum(
        1 for i in inv["inputs"]
        if i["type"] in ("text", "email", "tel", "url", "number")
    ) + len(inv["textareas"]) + len(inv["selects"])
    if fillable < 1:
        return False, "no fillable field"
    submits = [b for b in inv["buttons"]
               if b["type"] == "submit" or "submit" in b["text"].lower()
               or "apply" in b["text"].lower()]
    if not submits:
        return False, "no submit/apply button"
    return True, "file input + fillable fields + submit button, no CAPTCHA"


def run() -> list[dict]:
    pool = json.loads((FIXTURES / "ashby_matrix_pool.json").read_text())
    rows: list[dict] = []
    with PlaywrightDriver() as driver:
        for form in pool["forms"]:
            started = time.monotonic()
            row: dict = {
                "form_no": form["form_no"],
                "company": form["company"],
                "title": form["title"],
                "department": form.get("department"),
                "location": form.get("location"),
                "apply_url": form["apply_url"],
            }
            captcha = ""
            navigate_retries = 0
            loaded = False
            nav_error = ""
            # One retry on a navigation timeout only (read-only load, not
            # a submission retry — a CAPTCHA is never retried).
            for attempt in range(2):
                try:
                    driver.navigate(form["apply_url"])
                    loaded = True
                    break
                except CaptchaDetected as exc:
                    captcha = str(exc)
                    loaded = True
                    break
                except Exception as exc:
                    nav_error = f"{type(exc).__name__}: {exc}"
                    if attempt == 0 and "Timeout" in type(exc).__name__:
                        navigate_retries = 1
                        continue
                    break
            if not loaded:
                row.update({
                    "loaded": False,
                    "load_ms": round((time.monotonic() - started) * 1000),
                    "navigate_retries": navigate_retries,
                    "error": nav_error,
                    "captcha": "", "form_present": False,
                    "controls_present": False,
                    "automatable": False, "automatable_reason": "page did not load",
                })
                rows.append(row)
                print(f"  [{form['form_no']:>2}] LOAD FAILED {form['company']}: "
                      f"{nav_error[:100]}")
                time.sleep(POLITE_DELAY_SECONDS)
                continue
            # Client-rendered forms mount late (and reCAPTCHA mounts later
            # still): wait for the first input, then re-check CAPTCHA —
            # the navigate-time check can miss a lazily mounted widget.
            mounted = driver.wait_for_mount("input", timeout_ms=20_000)
            late_captcha = driver.detect_captcha_detail()
            if late_captcha:
                captcha = late_captcha
            try:
                inv = driver.inspect_form()
            except Exception as exc:
                row.update({
                    "loaded": True,
                    "load_ms": round((time.monotonic() - started) * 1000),
                    "navigate_retries": navigate_retries,
                    "error": f"inspect failed: {type(exc).__name__}: {exc}",
                    "captcha": captcha, "form_present": False,
                    "controls_present": False,
                    "automatable": False,
                    "automatable_reason": "inspection failed",
                })
                rows.append(row)
                time.sleep(POLITE_DELAY_SECONDS)
                continue
            if captcha:
                inv["captcha"] = captcha
            ok, reason = automatable_shape(inv)
            row.update({
                "loaded": True,
                "load_ms": round((time.monotonic() - started) * 1000),
                "navigate_retries": navigate_retries,
                "mounted": mounted,
                "error": "",
                "captcha": inv["captcha"] or captcha,
                "form_present": inv["form_present"],
                "controls_present": inv["controls_present"],
                "title_on_page": inv["title"],
                "inputs": inv["inputs"],
                "textareas": inv["textareas"],
                "selects": inv["selects"],
                "buttons": inv["buttons"],
                "file_inputs": inv["file_inputs"],
                "automatable": ok,
                "automatable_reason": reason,
            })
            rows.append(row)
            print(f"  [{form['form_no']:>2}] {'OK ' if ok else 'NO '} "
                  f"{form['company']}: {reason} "
                  f"(fields={len(inv['inputs']) + len(inv['textareas']) + len(inv['selects'])}, "
                  f"file={inv['file_inputs']}, captcha={inv['captcha'] or 'none'})")
            time.sleep(POLITE_DELAY_SECONDS)
    return rows


def render_markdown(stamp: str, rows: list[dict]) -> str:
    ok = sum(1 for r in rows if r["automatable"])
    lines = [
        f"# Ashby 20-form test matrix — {stamp}",
        "",
        "Read-only inspection of 20 real Ashby application forms (2 per "
        "company, 10 companies) in headless Chromium. Nothing was filled, "
        "clicked, or submitted.",
        "",
        f"**Automatable shape: {ok}/{len(rows)} forms.** "
        "The gate stays CLOSED — opening it needs a human review and "
        "`open_ashby_gate(flags, forms_tested)`.",
        "",
        "CAPTCHA column = a challenge widget present in the DOM at "
        "inspection time. On Ashby that is reCAPTCHA Enterprise, which is "
        "normally the invisible badge (dormant, no checkbox on load) — "
        "presence in the DOM is not the same as a visible challenge. The "
        "driver currently treats any presence as `CaptchaDetected`, so a "
        "dormant badge still hands off; distinguishing dormant from active "
        "is a design decision, not something this script makes.",
        "",
        "| # | Company | Role | Loaded | CAPTCHA | File input | Fields | Submit button | Automatable |",
        "|---|---------|------|--------|---------|------------|--------|---------------|-------------|",
    ]
    for r in rows:
        fields = (
            len(r.get("inputs", [])) + len(r.get("textareas", []))
            + len(r.get("selects", []))
        ) if r.get("loaded") and not r.get("error", "").startswith("inspect") else "-"
        submit = "-"
        for b in r.get("buttons", []):
            if b["type"] == "submit" or "submit" in b["text"].lower() \
                    or "apply" in b["text"].lower():
                submit = b["text"] or "(submit)"
                break
        lines.append(
            f"| {r['form_no']} | {r['company']} | {r['title'][:40]} | "
            f"{'yes' if r['loaded'] else 'NO'} | {r.get('captcha') or 'none'} | "
            f"{r.get('file_inputs', '-')} | {fields} | {submit[:30]} | "
            f"{'YES' if r['automatable'] else 'no — ' + r['automatable_reason']} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = run()
    RESULTS.mkdir(parents=True, exist_ok=True)
    json_path = RESULTS / f"ashby_matrix_{today}.json"
    json_path.write_text(json.dumps(
        {"checked_at_utc": stamp, "read_only": True, "rows": rows}, indent=2))
    md_path = RESULTS / f"ashby_matrix_{today}.md"
    md_path.write_text(render_markdown(stamp, rows))
    ok = sum(1 for r in rows if r["automatable"])
    print(f"matrix done: {ok}/{len(rows)} automatable -> {json_path} + {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
