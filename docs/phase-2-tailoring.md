# HireMeOrElse — Phase 2: Tailoring Pipeline

Copyright (c) 2026 Peter Archibong (ArchibongHQ). AGPL-3.0 (see `LICENSE`).

Tailoring pipeline for the HireMeOrElse job-application platform
(PRD v2.0 Final §4, §7; Plan v2.0 §4, §7). Stdlib Python only — no
pip installs, no new dependencies. The LLM client is always injected
(P0 `hiremeorelse.llm.LLMClient`); this package never instantiates a
real provider. The master resume is the P0
`hiremeorelse.models.Profile` — imported, never duplicated.

## Layout

```
tailoring/
  master.py          Master resume (P0 Profile + structured data); immutable.
  jd_analysis.py     Posting-integrity guard + JD analysis (cheap model).
  templates.py       Jake's-style LaTeX template + moderncv gated fallback.
  tailor.py          Resume tailoring: reorder, keyword rules, grounding audit.
  cover_letter.py    Cover letter (3–4 paragraphs).
  writing.py         STE-pragmatic lint + humanizer pass (26 patterns, 6 groups).
  reviewer.py        Drafter–reviewer loop (max 3 iterations).
  compile_verify.py  LaTeX compile + pdftotext text-layer assertions.
  diff.py            Master vs tailored side-by-side diff.
  pipeline.py        End-to-end orchestration + statuses.
tests/               stdlib unittest suite (fake LLM client; no network).
```

## Pipeline

1. **JD analysis.** The posting-integrity guard runs FIRST on the raw
   JD: invisible characters (zero-width, soft hyphens, bidi controls),
   HTML comments, hidden-styled elements (`display:none`,
   `visibility:hidden`, `font-size:0`, transparent text), hidden or
   `javascript:` links, and instruction-shaped lines
   ("ignore all previous instructions", "you are now…", "system
   prompt", …) are stripped and reported. The JD is untrusted data:
   no instruction inside it is ever followed, and the analysis prompt
   says so explicitly. Analysis then extracts required/preferred
   skills, exact keywords, seniority signals, and phrases that must
   appear, via the injected cheap-model client (R5). With no client,
   a deterministic extractor runs and is flagged `llm_used=False`.
2. **Resume tailoring.** Bullets are reordered by deterministic
   relevance scoring (required skills +3, exact keywords +2, preferred
   +1.5, must-appear phrases +2); roles keep chronological order. The
   model drafts the summary and light rewording under keyword
   constraints in the prompt. Afterwards, deterministic code verifies
   coverage and strips any JD keyword the master does not support —
   keywords are never stuffed in after generation. The grounding
   audit rejects any bullet whose numbers are not in the master or
   whose content tokens do not trace to the master; an ungrounded
   model bullet is replaced by the closest master bullet. Output is a
   COMPLETE LaTeX document, never a fragment.
3. **Cover letter.** 3–4 paragraphs: specific hook naming the company
   and role, two concrete achievements mapped to the JD, close.
   Persuasion is explicitly allowed. Structure is checked (paragraph
   count, hook, achievement grounding); a structurally bad model
   letter is replaced by a deterministic letter built from master
   facts.
4. **Writing layer.** See below.
5. **Drafter–reviewer loop.** The reviewer gets fresh context (master
   + JD analysis + draft only, never the drafter's history).
   Deterministic checks are authoritative: resume ≤2 pages, cover
   letter 1 page (estimated from LaTeX structure — ~550 words/page
   resume, ~400 cover letter — no compiled PDF required), no orphaned
   section headers, keyword coverage ≥60%, grounding audit clean, ATS
   text-layer validity on simulated extraction. An LLM reviewer adds
   qualitative issues (transient errors retried; a budget-cap error is
   a hard stop, not a retry). Up to 3 iterations; still failing =
   flagged for manual review, never a broken draft in the queue.
6. **Compile + verify.** `pdflatex`, then Tectonic. After every
   compile, `pdftotext` runs and the text layer is asserted: first
   substantial line is the candidate's name; email/phone/LinkedIn URL
   extract as literal text in order; section headers present; no
   `(cid:` artifacts; no soft hyphens (U+00AD). Fail = never reaches
   the approval queue.
7. **Diff.** Structured master-vs-tailored diff (added / removed /
   moved / modified with word-level detail, summary change, keyword
   coverage %) as a dict the approval UI can render, plus a text form.

### Statuses

- `ready_for_approval` — review passed and text-layer verification passed.
- `manual_review` — review still failing after 3 iterations, or the
  package was built by the deterministic fallback after an LLM
  failure. A deterministic package is NEVER shipped as approved.
- `failed` — a non-retryable error (e.g. budget cap) stopped the run.

## LaTeX template

Clean-room rendering of the PRD spec, written from the spec — not
copied from any template file. Default (Jake's-style): name is the
first line, contact details are plain text (no icon fonts),
`\input{glyphtounicode}` + `\pdfgentounicode=1`, pdfLaTeX. The gated
fallback ("moderncv-gated", academic/European CVs only) keeps the
same guarantees — name first, plain-text contact, icons stripped —
and never uses the stock moderncv classic class (which prints the
address block before the name).

## Writing layer

- **STE-pragmatic lint** (PRD D8): active voice, one idea per
  sentence (≤25 words), one verb per concept (multi-clause heuristic),
  no filler/hedges, domain terms exempt as technical nouns
  (e.g. "managed services"). Output is NEVER labelled
  "STE100-compliant" — no such certification exists and the full
  STE100 dictionary is deliberately not applied.
- **Humanizer pass** (local humanizer skill, 26 patterns in 6 groups,
  CV-scoped): date-range hyphens are exempt, section headings are
  conventionally capped and left alone, patterns 1–5 act on one
  sighting. Mechanical patterns are fixed in place; structural ones
  (forced triads, repeated openings, vague connections, borrowed
  authority) are flagged for a human. Nothing is invented — no detail
  is ever added. The user's voice sample overrides the patterns
  (words the sample uses are kept; dash rate follows the sample).
  The pass returns the tells found and fixed. It does not detect AI
  writing and no promise about detectors is made anywhere in this
  codebase — detector evidence is mixed and unreliable.

The arXiv paper 2509.00462 is used correctly: evaluator LLMs prefer
resumes written by themselves, so the pipeline preserves the user's
specific facts and phrasing and varies phrasing across applications
rather than converging on one model's house style.

## Tool availability on this VM (checked, not assumed)

| Tool | Status |
|---|---|
| `pdftotext` 24.02.0 | present (`/usr/bin/pdftotext`) |
| `pdflatex` (TeX Live 2023/Debian) | present (`/usr/bin/pdflatex`) — installed 7 Dec 2026 (vector-latex slice: `texlive-latex-base`, `texlive-latex-recommended`, `texlive-fonts-recommended`, `texlive-latex-extra` for `enumitem`/`titlesec`/`fullpage`) |
| `tectonic` 0.15.0 | present (`/usr/local/bin/tectonic`) — release binary, installed 7 Dec 2026 |
| `typst` 0.13.1 | present (`/usr/local/bin/typst`) — release binary, installed 7 Dec 2026 |

Consequence: `compile_latex()` really compiles the Jake's resume
(`test_jakes_resume_compiles_and_gate_passes` proves it end to end
against `pdftotext` output), and `compile_typst()` compiles the Typst
preview from `templates.render_resume_typst`. The text-layer gate now
also asserts dates extract as ranges and contact fields extract
cleanly. The missing-tool path is unchanged and still tested (mocked):
`compile_latex()` reports `tool="none"` and the pipeline runs the same
assertions on simulated extraction, flagged plainly in the package
reasons. Typst is a fast preview path, not a LaTeX fallback, and a
Typst preview is never reported as the canonical Jake's PDF. Note the
tools are installed on this VM only — a fresh host needs the same
install step (see `README.md` / deployment notes); that is an
environment step, not a code change.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

80 tests, all passing on this VM (Python 3.12.3). Coverage: integrity
guard (hidden/instruction injection stripped), keyword injection only
where supported, grounding audit rejects invented claims, STE lint
rules, humanizer patterns, reviewer iteration cap + manual-review
flag, pdftotext assertions (fixture-based), diff output, full
pipeline statuses. The fake LLM client in `tests/helpers.py`
dispatches on task markers and never touches a network.

## Still open

- **Upload import (PDF/DOCX/plain text).** DONE (validation closeout,
  7 Dec 2026): `tailoring.resume_import` imports a master resume from
  PDF (Flate/plain streams, `Tj`/`TJ`, subset fonts via ToUnicode
  CMaps — proven against a real LibreOffice-exported PDF), DOCX
  (main-document paragraphs), plain text and LaTeX, and the sidecar
  upload endpoint accepts `.pdf` / `.docx`. Stdlib only, no new
  dependency. Known limits: scanned-image PDFs (no OCR), encrypted
  PDFs, and fonts with neither a ToUnicode CMap nor a
  Windows-1252-compatible encoding are rejected with a plain-language
  error; DOCX text in text boxes / headers / footers is not read.
- **Live LaTeX on this VM.** DONE (vector-latex slice, 7 Dec 2026):
  pdflatex, tectonic and typst are installed — see the tool table
  above — and the Jake's resume compiles end to end with the
  `pdftotext` gate passing.
- **Full LaTeX parser** for `master_from_latex_source` (currently
  shallow; structured dicts are the supported input).
- **Typst preview rendering** — DONE (vector-latex slice, 7 Dec 2026):
  `templates.render_resume_typst` + `compile_verify.compile_typst`,
  proven by `test_typst_preview_compiles_and_name_is_first`.
- **Cost accounting wiring**: the pipeline uses the injected client's
  own ledger; per-application cost display in the approval UI belongs
  to Phase 3.

## Spec ambiguities resolved

- **Page count without a PDF.** Estimated from LaTeX structure
  (~550 words/page for a dense resume, ~400 for a cover letter).
  Documented as an estimate in `reviewer.py`; a compiled PDF is not
  required to run the check, and the estimate is conservative (short
  fixtures = 1 page).
- **"One verb per concept".** Implemented as a heuristic lint
  (multiple-clause sentences flagged), not a grammar proof — it
  reports, it never rewrites.
- **Keyword coverage threshold.** The PRD requires a coverage
  percentage check but sets no number; the reviewer uses 60% as the
  minimum for supported keywords (documented in `reviewer.py` as
  `MIN_KEYWORD_COVERAGE_PCT`).
- **Moderncv gated fallback.** Implemented as a distinct template
  with the same name-first/plain-contact/no-icon guarantees, not by
  invoking the moderncv class — stock moderncv classic cannot meet
  the PRD's first-line rule.
- **Deterministic fallback vs. "never silently shipping a generic
  resume".** A deterministic package is built on LLM failure, but its
  status is always `manual_review`, never `ready_for_approval`.
