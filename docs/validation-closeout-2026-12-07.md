# Validation closeout — Workable/Breezy live fetch, apply-URL checks, PDF/DOCX import

Date: 2026-12-07 (evening, WAT). Worktree: `validation/closeout-gaps`
off `main` at `b27500b`. All probes are read-only GETs; no application
was submitted, no LinkedIn/Indeed automation was used.

## 1. Workable / Breezy live fetch — DONE

Sampled 5 Workable + 5 Breezy seed boards through the repo adapters
(`discovery.workable.fetch`, `discovery.breezy.fetch`), no auth, no
errors. This re-verifies the 7 Dec morning seed-list validation
(`docs/seed-list-validation.md`: Breezy 43/43, Workable 45 + 4
valid-empty) and clears the "re-verify against a live board" note in
`discovery/workable.py`.

| Board | Jobs fetched | Seconds |
|---|---|---|
| Workable `huggingface` | 9 | 3.4 |
| Workable `amartha` | 541 | 4.1 |
| Workable `capgemini-insurance` | 446 | 5.4 |
| Workable `cxg` | 1598 | 6.3 |
| Workable `citywide` | 506 | 7.0 |
| Breezy `busha` | 8 | 3.0 |
| Breezy `bitdeer` | 126 | 3.8 |
| Breezy `census` | 13 | 3.6 |
| Breezy `asb-freight-co` | 150 | 4.2 |
| Breezy `blue-sky-hospitality-solutions` | 174 | 4.2 |

Note: the Workable `capgemini-insurance` feed returns 446 entries for
238 unique shortcodes — the feed itself repeats postings (one entry
per location/department). This is a non-issue for the pipeline: the
scheduler dedupes by URL-derived lead id (`discovery.scheduler.dedup_key`
+ `SeenStore`), so repeats collapse before the gate.

## 2. Live apply-URL checking — DONE

14 apply URLs sampled from the fetched boards, each checked with
`discovery.gate.check_apply_url_full` plus a recorded HTTP status and
redirect chain:

- Workable (10 URLs): every one returns **200** after a single **301**
  from the short `https://apply.workable.com/j/<shortcode>` URL to the
  slugged `https://apply.workable.com/<slug>/j/<shortcode>` URL.
  Gate verdict `ok` on all 10.
- Breezy (4 URLs): every one returns **200** with no redirect
  (`https://<slug>.breezy.hr/p/<id>-<slug>`). Gate verdict `ok` on all 4.

No 404s, no generic-careers redirects, no fetch errors in the sample.
The gate's live check (`check_apply_url` / `check_apply_url_full`) was
already implemented; this closes the gap empirically.

## 3. PDF/DOCX master-resume import — DONE

Was open work (`docs/phase-2-tailoring.md`, "Upload import
(PDF/DOCX/plain text)"): the master resume accepted only a structured
dict or LaTeX source, and the sidecar upload endpoint rejected `.pdf`
/ `.docx` with 415. Now implemented, stdlib only (no new dependency):

- `tailoring/resume_import.py` — `import_master_resume(bytes, filename)`
  dispatches on extension (`.pdf` / `.docx` / `.txt` / `.md` / `.tex`).
  PDF: Flate/plain streams, `Tj` / `TJ` (literal + hex strings, arrays),
  line breaks from `T*` and `BT`/`ET` boundaries, subset fonts decoded
  through their ToUnicode CMaps (Windows-1252 fallback). DOCX: main
  document paragraphs via `zipfile` + `xml.etree`. Structuring recovers
  name, email, phone, LinkedIn URL, summary, skills, experience roles
  with bullets and dates, education; the full extracted text is kept as
  `raw_text` and included in `MasterResume.all_text()`, so grounding
  covers every word even where the section parse is thin.
- `hiremeorelse/sidecar.py` — `POST /api/v1/settings/master-resume`
  accepts `.pdf` / `.docx`; unparseable files are 400
  (`bad_master_resume`), unsupported types stay 415, the 1 MB cap and
  the non-UTF-8 400 for text files are unchanged.
- Tests: `tests/test_resume_import.py` (21 tests, incl. a real
  LibreOffice-exported PDF with a subset font + ToUnicode CMap, and a
  pdflatex test that skips when pdflatex is absent) and 3 new sidecar
  endpoint tests. Full suite green (see below).

Known limits (reported by the importer, never papered over): scanned
image PDFs (no OCR), encrypted PDFs, fonts with neither a ToUnicode
CMap nor a Windows-1252-compatible encoding; DOCX text in text boxes,
headers/footers or embedded objects is not read.

## Verification

- Python suite (`python3 -m unittest discover -s tests`): green.
- Sidecar tests need the optional extra (`pip install '.[sidecar]'` —
  FastAPI is not installed in the default VM Python, so they skip
  there); verified green in a throwaway venv with the extra installed.
- `npm run build` + `npm run typecheck` in `app/`: unchanged by this
  slice (no frontend files touched); run as part of the verifier pass.
