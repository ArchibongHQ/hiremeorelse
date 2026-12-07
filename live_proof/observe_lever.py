# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 3 live proof. AGPL-3.0.
"""Lever hCaptcha live observation (PRD §9; Plan §9).

Loads each real Lever application form in
``live_proof/fixtures/lever_pool.json`` in a real headless Chromium and
records, per form, WITHOUT touching any form control:

- whether the page loaded;
- whether an hCaptcha / Turnstile / reCAPTCHA challenge is present in
  the DOM on initial load (widget, iframe, or script tag) — and, if so,
  whether the widget is visibly rendered or only the script is loaded;
- the form inventory (fields, file inputs, checkbox/radio inputs —
  the PRD notes Lever may trigger hCaptcha on checkbox/radio clicks);
- the submit-button label.

READ-ONLY. Nothing is filled and nothing is clicked — in particular no
checkbox or radio is clicked, because that is the interaction the PRD
says may trigger the challenge, and a triggered challenge must never
be solved, retried, or bypassed. If a challenge is already present on
load, this script observes it and stops there; that IS the observation.

Writes ``live_proof/results/lever_hcaptcha_<date>.json`` and the
matching ``.md``. Run from the repo root::

    python live_proof/observe_lever.py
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


def observe(driver: PlaywrightDriver, form: dict) -> dict:
    """Observe one Lever form. No clicks, no fills."""
    started = time.monotonic()
    row: dict = {
        "company": form["company"],
        "title": form["title"],
        "apply_url": form["apply_url"],
    }
    captcha = ""
    try:
        driver.navigate(form["apply_url"])
    except CaptchaDetected as exc:
        captcha = str(exc)
    except Exception as exc:
        row.update({
            "loaded": False,
            "load_ms": round((time.monotonic() - started) * 1000),
            "error": f"{type(exc).__name__}: {exc}",
        })
        return row
    try:
        # Client-rendered forms mount late (and a challenge widget mounts
        # later still): wait for the first input, then re-check CAPTCHA.
        driver.wait_for_mount("input", timeout_ms=20_000)
        late_captcha = driver.detect_captcha_detail()
        if late_captcha:
            captcha = late_captcha
        inv = driver.inspect_form()
        if captcha:
            inv["captcha"] = captcha
        page = driver._page
        # Script-level signals: is the hCaptcha script even loaded, and
        # is a widget rendered? (A widget on load means the challenge is
        # live before any interaction; a bare script means it arms later.)
        html = page.content()
        checks = {
            "hcaptcha_script_in_html": "hcaptcha.com" in html,
            "hcaptcha_widget_rendered": page.locator(
                ".h-captcha iframe, [data-hcaptcha-widget-id]").count() > 0,
            "turnstile_script_in_html": "challenges.cloudflare.com" in html,
            "recaptcha_script_in_html": "recaptcha" in html.lower(),
        }
        checkbox_radio = sum(
            1 for i in inv["inputs"] if i["type"] in ("checkbox", "radio"))
        row.update({
            "loaded": True,
            "load_ms": round((time.monotonic() - started) * 1000),
            "error": "",
            "captcha": inv["captcha"] or captcha,
            "form_present": inv["form_present"],
            "title_on_page": inv["title"],
            "inputs": inv["inputs"],
            "textareas": inv["textareas"],
            "selects": inv["selects"],
            "buttons": inv["buttons"],
            "file_inputs": inv["file_inputs"],
            "checkbox_radio_inputs": checkbox_radio,
            **checks,
        })
    except Exception as exc:
        row.update({
            "loaded": True,
            "load_ms": round((time.monotonic() - started) * 1000),
            "error": f"inspect failed: {type(exc).__name__}: {exc}",
        })
    return row


def render_markdown(stamp: str, rows: list[dict]) -> str:
    lines = [
        f"# Lever hCaptcha live observation — {stamp}",
        "",
        "Read-only observation of real Lever application forms in headless "
        "Chromium. Nothing was filled and nothing was clicked — no checkbox "
        "or radio was touched, because that is the interaction the PRD says "
        "may trigger the challenge, and a triggered challenge is never "
        "solved, retried, or bypassed.",
        "",
        "| Company | Role | Loaded | CAPTCHA on load | hCaptcha script | Widget rendered | Checkbox/radio | File input | Submit button |",
        "|---------|------|--------|-----------------|-----------------|-----------------|----------------|------------|---------------|",
    ]
    for r in rows:
        submit = "-"
        for b in r.get("buttons", []):
            if b["type"] == "submit" or "submit" in b["text"].lower() \
                    or "apply" in b["text"].lower():
                submit = b["text"] or "(submit)"
                break
        lines.append(
            f"| {r['company']} | {r['title'][:40]} | "
            f"{'yes' if r.get('loaded') else 'NO'} | {r.get('captcha') or 'none'} | "
            f"{r.get('hcaptcha_script_in_html', '-')} | "
            f"{r.get('hcaptcha_widget_rendered', '-')} | "
            f"{r.get('checkbox_radio_inputs', '-')} | "
            f"{r.get('file_inputs', '-')} | {submit[:30]} |"
        )
    lines += [
        "",
        "Reading the table: a widget rendered on load means the challenge "
        "is live before any interaction; a script present with no widget "
        "means hCaptcha arms later (e.g. on a checkbox/radio click, per "
        "the PRD) — that trigger was NOT exercised here, by design.",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    pool = json.loads((FIXTURES / "lever_pool.json").read_text())
    rows: list[dict] = []
    with PlaywrightDriver() as driver:
        for form in pool["forms"]:
            row = observe(driver, form)
            rows.append(row)
            print(f"  {row['company']}: loaded={row.get('loaded')} "
                  f"captcha={row.get('captcha') or 'none'} "
                  f"hcaptcha_script={row.get('hcaptcha_script_in_html')} "
                  f"widget={row.get('hcaptcha_widget_rendered')} "
                  f"checkbox/radio={row.get('checkbox_radio_inputs')}")
            time.sleep(POLITE_DELAY_SECONDS)
    RESULTS.mkdir(parents=True, exist_ok=True)
    json_path = RESULTS / f"lever_hcaptcha_{today}.json"
    json_path.write_text(json.dumps(
        {"checked_at_utc": stamp, "read_only": True,
         "note": "No form control was clicked; trigger behaviour not exercised.",
         "rows": rows}, indent=2))
    md_path = RESULTS / f"lever_hcaptcha_{today}.md"
    md_path.write_text(render_markdown(stamp, rows))
    print(f"lever observation done -> {json_path} + {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
