# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 2 Tailoring Pipeline. AGPL-3.0.
"""Drafter–reviewer loop (PRD §7 step 4; Plan §7 step 5).

The reviewer is a separate pass with fresh context: it receives only
the master resume, the JD analysis and the current draft — never the
drafter's conversation history. Deterministic checks are authoritative
(page count, orphaned headers, keyword coverage, grounding audit, ATS
text-layer validity); an LLM reviewer adds qualitative issues on top
and is retried on transient errors, but its absence never blocks the
deterministic checks.

Up to 3 iterations. Still failing after 3 = flagged for manual review,
never a broken draft in the queue.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .compile_verify import assert_text_layer
from .jd_analysis import JDAnalysis, _extract_json
from .master import MasterResume
from .tailor import grounding_audit
from .templates import latex_to_text

MAX_ITERATIONS = 3
# Page estimates: a dense Jake's-style resume page holds roughly 550
# words; a cover-letter page roughly 400. These are estimates from
# LaTeX structure — a compiled PDF is not required to run the check.
RESUME_WORDS_PER_PAGE = 550
COVER_LETTER_WORDS_PER_PAGE = 400
MIN_KEYWORD_COVERAGE_PCT = 60.0


@dataclass
class ReviewCheck:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class ReviewResult:
    passed: bool
    checks: list[ReviewCheck] = field(default_factory=list)
    iterations: int = 0
    manual_review: bool = False
    manual_review_reasons: list[str] = field(default_factory=list)
    llm_reviewer_used: bool = False
    llm_reviewer_error: str = ""

    def failed_checks(self) -> list[ReviewCheck]:
        return [c for c in self.checks if not c.passed]


def estimate_pages(latex: str, kind: str) -> int:
    """Estimate page count from LaTeX structure (no PDF required)."""
    words = len(latex_to_text(latex).split())
    per_page = (
        RESUME_WORDS_PER_PAGE if kind == "resume" else COVER_LETTER_WORDS_PER_PAGE
    )
    return max(1, -(-words // per_page))


def find_orphaned_headers(latex: str) -> list[str]:
    """Section headers with no content before the next header / end."""
    sections = list(re.finditer(r"\\section\{([^}]*)\}", latex))
    orphaned: list[str] = []
    for i, match in enumerate(sections):
        start = match.end()
        end = sections[i + 1].start() if i + 1 < len(sections) else latex.find("\\end{document}", start)
        if end < 0:
            end = len(latex)
        body = latex_to_text(latex[start:end]).strip()
        if not body:
            orphaned.append(match.group(1))
    return orphaned


def deterministic_review(
    master: MasterResume,
    resume_latex: str,
    cover_letter_latex: str,
    jd: JDAnalysis,
    keyword_coverage_pct: float,
    grounding_issues: list,
) -> list[ReviewCheck]:
    """The authoritative checks — all deterministic, no model call."""
    checks: list[ReviewCheck] = []
    resume_pages = estimate_pages(resume_latex, "resume")
    checks.append(
        ReviewCheck(
            "resume_page_count", resume_pages <= 2,
            f"resume estimated at {resume_pages} page(s) (limit 2)",
        )
    )
    letter_pages = estimate_pages(cover_letter_latex, "cover_letter")
    checks.append(
        ReviewCheck(
            "cover_letter_page_count", letter_pages <= 1,
            f"cover letter estimated at {letter_pages} page(s) (limit 1)",
        )
    )
    orphaned = find_orphaned_headers(resume_latex) + find_orphaned_headers(cover_letter_latex)
    checks.append(
        ReviewCheck(
            "no_orphaned_headers", not orphaned,
            f"orphaned headers: {orphaned}" if orphaned else "no orphaned headers",
        )
    )
    checks.append(
        ReviewCheck(
            "keyword_coverage",
            keyword_coverage_pct >= MIN_KEYWORD_COVERAGE_PCT,
            f"supported JD keyword coverage {keyword_coverage_pct}% "
            f"(minimum {MIN_KEYWORD_COVERAGE_PCT}%)",
        )
    )
    checks.append(
        ReviewCheck(
            "grounding_audit", not grounding_issues,
            f"{len(grounding_issues)} ungrounded claim(s)"
            if grounding_issues else "every claim traces to the master",
        )
    )
    # ATS text-layer validity on simulated extraction (LaTeX -> text).
    # This is the same assertion set compile_verify runs on real
    # pdftotext output; here it guards the draft before any compile.
    resume_text = latex_to_text(resume_latex)
    assertions = assert_text_layer(
        resume_text,
        name=master.full_name,
        email=master.email,
        phone=master.phone,
        linkedin_url=master.linkedin_url,
        sections=["Summary", "Skills", "Experience"],
    )
    failed = [a for a in assertions if not a.passed]
    checks.append(
        ReviewCheck(
            "ats_text_layer",
            not failed,
            "; ".join(a.detail for a in failed) if failed else "text layer valid",
        )
    )
    return checks


REVIEWER_PROMPT = """[TASK: REVIEW_DRAFT]
You review a tailored resume draft. You have fresh context: only the
master resume, the job description analysis, and the draft below.
Judge only what is in front of you.

Return JSON only:
{"verdict": "pass" | "fail", "issues": [str, ...]}
Fail the draft if any claim is not traceable to the master resume, if
a JD keyword is used where the master does not support it, or if the
tone or facts misrepresent the candidate. List every issue plainly.

MASTER RESUME:
{master}

JD ANALYSIS (required skills: {required}; preferred: {preferred}):
{jd}

DRAFT RESUME (LaTeX):
{resume}

DRAFT COVER LETTER (LaTeX):
{letter}
"""


def _is_transient_error(exc: Exception) -> bool:
    """Budget-cap errors are a hard stop, not transient; other LLM
    errors are treated as transient and retryable."""
    name = type(exc).__name__
    return name not in ("BudgetCapExceeded",)


def llm_review(
    master: MasterResume,
    jd: JDAnalysis,
    jd_text: str,
    resume_latex: str,
    cover_letter_latex: str,
    client,
    retries: int = 2,
) -> tuple[bool, list[str], str]:
    """LLM reviewer pass. Returns (used, issues, error).

    Transient errors are retried ``retries`` times; a budget-cap error
    is returned immediately as a non-transient error.
    """
    prompt = (
        REVIEWER_PROMPT.replace("{master}", master.all_text())
        .replace("{required}", ", ".join(jd.required_skills))
        .replace("{preferred}", ", ".join(jd.preferred_skills))
        .replace("{jd}", jd_text)
        .replace("{resume}", resume_latex)
        .replace("{letter}", cover_letter_latex)
    )
    last_error: Exception | None = None
    for _attempt in range(retries + 1):
        try:
            response = client.complete(prompt, purpose="review", max_tokens=1024)
            data = _extract_json(response.text)
            issues = [str(i) for i in (data.get("issues") or [])]
            if str(data.get("verdict", "")).lower() == "fail" and not issues:
                issues = ["reviewer verdict: fail (no detail given)"]
            return True, issues, ""
        except Exception as exc:  # noqa: BLE001 - retry policy is the point
            last_error = exc
            if not _is_transient_error(exc):
                return False, [], f"non-transient reviewer error: {exc}"
    return False, [], f"reviewer unavailable after retries: {last_error}"


def review_loop(
    master: MasterResume,
    jd: JDAnalysis,
    jd_text: str,
    drafter,
    client=None,
    max_iterations: int = MAX_ITERATIONS,
) -> ReviewResult:
    """Run the drafter–reviewer loop.

    ``drafter`` is a callable ``(attempt: int, feedback: list[str]) ->
    Draft`` where Draft has ``resume_latex``, ``cover_letter_latex``,
    ``keyword_coverage_pct`` and ``grounding_issues`` attributes (see
    pipeline.TailoredDraft). Returns the final review; a draft that
    still fails after ``max_iterations`` is flagged manual_review.
    """
    feedback: list[str] = []
    result = ReviewResult(passed=False)
    for attempt in range(1, max_iterations + 1):
        draft = drafter(attempt, feedback)
        checks = deterministic_review(
            master,
            draft.resume_latex,
            draft.cover_letter_latex,
            jd,
            draft.keyword_coverage_pct,
            draft.grounding_issues,
        )
        llm_used = False
        llm_error = ""
        if client is not None:
            llm_used, llm_issues, llm_error = llm_review(
                master, jd, jd_text, draft.resume_latex, draft.cover_letter_latex, client
            )
            for issue in llm_issues:
                checks.append(ReviewCheck("llm_reviewer_issue", False, issue))
        result = ReviewResult(
            passed=all(c.passed for c in checks),
            checks=checks,
            iterations=attempt,
            llm_reviewer_used=llm_used,
            llm_reviewer_error=llm_error,
        )
        if result.passed:
            return result
        feedback = [f"{c.name}: {c.detail}" for c in result.failed_checks()]
    result.manual_review = True
    result.manual_review_reasons = [
        f"{c.name}: {c.detail}" for c in result.failed_checks()
    ]
    return result
