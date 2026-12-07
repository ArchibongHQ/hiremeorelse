# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 2 Tailoring Pipeline. AGPL-3.0.
"""End-to-end tailoring pipeline (PRD §7).

Orchestrates: JD integrity guard + analysis -> resume tailoring ->
cover letter -> STE lint + humanizer -> drafter–reviewer loop ->
compile + pdftotext verification -> diff. Statuses:

- ``ready_for_approval``: review passed AND text-layer verification
  passed (or no compiler available but the simulated-extraction
  assertions passed — flagged honestly as ``compiled=False``).
- ``manual_review``: review still failing after 3 iterations, or the
  pipeline fell back to the deterministic package after an LLM
  failure. A deterministic package is NEVER shipped as approved.
- ``failed``: a non-retryable error (e.g. budget cap) stopped the run;
  no package is produced.

Transient LLM errors are retried (up to 2 retries per call site);
other failures fall back to the deterministic package.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .compile_verify import (
    assert_text_layer,
    assertions_pass,
    available_tools,
    compile_latex,
    extract_text_from_pdf,
)
from .cover_letter import deterministic_cover_letter, generate_cover_letter
from .diff import ResumeDiff, diff_resumes
from .jd_analysis import analyze_jd
from .master import MasterResume
from .reviewer import review_loop
from .tailor import TailoredResume, reorder_experience, tailor_resume
from .templates import latex_to_text, render_cover_letter_latex, render_resume_latex
from .writing import humanize_latex, lint_latex

from hiremeorelse.llm import BudgetCapExceeded


def _is_budget_cap(exc: BaseException) -> bool:
    """True when ``exc`` is a BudgetCapExceeded, by module + name.

    Identity (``isinstance``) is not enough: the heartbeat suite
    deliberately evicts ``hiremeorelse.llm`` from ``sys.modules`` to
    prove the digest path never imports it, so a later import creates
    a second module object — and a second exception class. A budget
    error must still stop the run no matter which copy raised it.
    """
    cls = type(exc)
    return (
        cls.__name__ == "BudgetCapExceeded"
        and cls.__module__ == "hiremeorelse.llm"
    ) or isinstance(exc, BudgetCapExceeded)


@dataclass
class TailoredDraft:
    resume_latex: str
    cover_letter_latex: str
    keyword_coverage_pct: float
    grounding_issues: list


@dataclass
class TailoringPackage:
    status: str  # ready_for_approval | manual_review | failed
    resume_latex: str = ""
    cover_letter_latex: str = ""
    diff: dict | None = None
    review: object | None = None
    compiled: bool = False
    compile_tool: str = "none"
    verification_passed: bool = False
    verification_detail: list = field(default_factory=list)
    deterministic_fallback: bool = False
    reasons: list[str] = field(default_factory=list)
    guard_stripped: list = field(default_factory=list)
    lint_issues: list = field(default_factory=list)
    humanizer_tells: list = field(default_factory=list)


def _deterministic_draft(
    master: MasterResume, jd, jd_text: str
) -> tuple[TailoredResume, str]:
    """Deterministic package: reorder + master summary + template letter.

    Clearly a fallback — the pipeline marks any package built this way
    manual_review, never ready_for_approval.
    """
    tailored = tailor_resume(master, jd, jd_text, client=None)
    paragraphs = deterministic_cover_letter(master, jd, jd.company, jd.role_title)
    letter_latex = render_cover_letter_latex(master, paragraphs, jd.company, jd.role_title)
    return tailored, letter_latex


def tailor_application(
    master: MasterResume,
    jd_text: str,
    client=None,
    reviewer_client=None,
    style: str = "jakes",
) -> TailoringPackage:
    """Run the full pipeline for one JD. See the module docstring."""
    reasons: list[str] = []
    try:
        analysis, guard = analyze_jd(jd_text, client)
    except Exception as exc:  # noqa: BLE001 - surfaced as failed, not hidden
        return TailoringPackage(status="failed", reasons=[f"JD analysis failed: {exc}"])

    # The reviewer's client defaults to the same injected client, but
    # the reviewer call itself is a fresh prompt (fresh context).
    review_client = reviewer_client if reviewer_client is not None else client

    state: dict = {"attempt": 0}

    def drafter(attempt: int, feedback: list[str]):
        state["attempt"] = attempt
        if client is None:
            tailored, letter_latex = _deterministic_draft(master, analysis, jd_text)
            state["tailored"] = tailored
            state["letter_latex"] = letter_latex
            return TailoredDraft(
                tailored.latex, letter_latex,
                tailored.keyword_coverage_pct, tailored.grounding_issues,
            )
        try:
            tailored = tailor_resume(master, analysis, jd_text, client, style=style)
            letter = generate_cover_letter(master, analysis, jd_text, client)
        except Exception as exc:
            if _is_budget_cap(exc):
                # A spent budget is not a transient failure: spend stops
                # and the run reports failed (see the review_loop call
                # below). It must not be swallowed into a fallback.
                raise
            # Non-transient LLM failure inside a draft: fall back to the
            # deterministic package for this attempt, flagged below.
            tailored, letter_latex = _deterministic_draft(master, analysis, jd_text)
            state["deterministic"] = True
            state["tailored"] = tailored
            state["letter_latex"] = letter_latex
            return TailoredDraft(
                tailored.latex, letter_latex,
                tailored.keyword_coverage_pct, tailored.grounding_issues,
            )
        state["tailored"] = tailored
        state["letter_latex"] = letter.latex
        return TailoredDraft(
            tailored.latex, letter.latex,
            tailored.keyword_coverage_pct,
            list(tailored.grounding_issues) + list(letter.grounding_issues),
        )

    try:
        review = review_loop(master, analysis, jd_text, drafter, review_client)
    except Exception as exc:
        if _is_budget_cap(exc):
            return TailoringPackage(
                status="failed",
                reasons=[f"LLM budget cap reached during tailoring: {exc}"],
            )
        raise
    # Keep the last reviewed draft. The previous code rebuilt the final
    # draft from scratch after the loop (2 extra LLM calls, up to 12 per
    # JD) — and the rebuilt text was never the text that was reviewed.
    # The drafter stashes each attempt's package in state; the last one
    # is exactly what the reviewer passed or flagged.
    tailored = state.get("tailored")
    letter_latex = state.get("letter_latex", "")
    if tailored is None:  # defensive: the loop always drafts at least once
        tailored, letter_latex = _deterministic_draft(master, analysis, jd_text)
        deterministic = True
    else:
        deterministic = client is None or bool(state.get("deterministic"))

    # Writing layer on the final drafts (lint + humanizer; the humanizer
    # pass is reported, LaTeX is only mechanically adjusted).
    lint = lint_latex(tailored.latex)
    _, humanizer = humanize_latex(tailored.latex, voice_sample=master.voice_sample)

    # Compile + verify.
    tools = available_tools()
    compile_result = compile_latex(tailored.latex, basename="resume")
    date_ranges = [
        (str(r.get("start", "")), str(r.get("end", "")))
        for r in master.experience()
        if r.get("start") and r.get("end")
    ]
    verification: list = []
    verification_passed = False
    compiled = False
    if compile_result.success and compile_result.pdf_path:
        compiled = True
        try:
            text = extract_text_from_pdf(compile_result.pdf_path)
            verification = assert_text_layer(
                text, name=master.full_name, email=master.email,
                phone=master.phone, linkedin_url=master.linkedin_url,
                sections=["Summary", "Skills", "Experience"],
                date_ranges=date_ranges,
            )
            verification_passed = assertions_pass(verification)
        except RuntimeError as exc:
            reasons.append(f"pdftotext unavailable after compile: {exc}")
    else:
        # No compiler on this host: run the same assertions on simulated
        # extraction (LaTeX -> text) and say so plainly.
        reasons.append(
            "no LaTeX compiler on this host ("
            f"pdflatex={tools['pdflatex']}, tectonic={tools['tectonic']}); "
            "verification ran on simulated extraction, not a real PDF"
        )
        verification = assert_text_layer(
            latex_to_text(tailored.latex),
            name=master.full_name, email=master.email,
            phone=master.phone, linkedin_url=master.linkedin_url,
            sections=["Summary", "Skills", "Experience"],
            date_ranges=date_ranges,
        )
        verification_passed = assertions_pass(verification)

    diff = diff_resumes(
        master, tailored.ordered_experience, tailored.summary,
        keyword_coverage_pct=tailored.keyword_coverage_pct,
    )

    if review.manual_review:
        reasons.extend(f"manual review: {r}" for r in review.manual_review_reasons)
    if deterministic:
        reasons.append("deterministic fallback package (LLM unavailable or failed)")
    if not verification_passed:
        reasons.append("text-layer verification failed")

    if review.passed and verification_passed and not deterministic:
        status = "ready_for_approval"
    elif review.passed and verification_passed and deterministic:
        # Deterministic packages are never silently approved.
        status = "manual_review"
    else:
        status = "manual_review"

    return TailoringPackage(
        status=status,
        resume_latex=tailored.latex,
        cover_letter_latex=letter_latex,
        diff=diff.to_dict(),
        review=review,
        compiled=compiled,
        compile_tool=compile_result.tool,
        verification_passed=verification_passed,
        verification_detail=[vars(a) for a in verification],
        deterministic_fallback=deterministic,
        reasons=reasons,
        guard_stripped=[vars(s) for s in guard.stripped],
        lint_issues=[vars(i) for i in lint.issues],
        humanizer_tells=[vars(t) for t in humanizer.tells],
    )
