# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 3 Approval Interface + Submission Engine. AGPL-3.0.
"""Approval cards (PRD §8; Plan §8).

One card per tailored application. The user sees:

- job summary (company, title, location, source URL, posting age)
- side-by-side diff (master resume vs tailored resume)
- cover letter preview
- fit-score breakdown (per-dimension, from P1 ranking)
- verification badge ("PDF verified for ATS text extraction" or the
  specific failure reason)
- cost per application (from the P0 CostLedger)
- actions: Approve -> Submit, Edit (returns LaTeX source for editing),
  Reject with optional reason.

Batch approval is allowed ONLY after each item's diff has been
reviewed: a batch approve records that every item's diff was viewed,
and refuses when any was not.

The queue is independent: "pending" is a first-class state, not an
error. New cards pile up while earlier ones await review.

Interface notes (P1/P2 are read, not imported — this package is
self-contained and duck-types their shapes, so it keeps working if
their internals move):

- Fit breakdown: P1 ``FitScore`` (``discovery.ranking.FitScore``) or a
  plain dict with the same keys. See :func:`fit_breakdown_from_p1`.
- Diff: P2 ``ResumeDiff.to_dict()`` (``tailoring.diff.ResumeDiff``) or
  a plain dict with the same keys. See :func:`diff_from_p2`.
- Verification: P2 ``TailoringPackage`` fields
  (``verification_passed``, ``verification_detail``, ``compiled``,
  ``reasons``). See :func:`verification_badge_from_p2`.
- Cost: P0 ``CostLedger`` records (``hiremeorelse.llm.CostLedger`` /
  ``LLMResponse``). See :func:`cost_for_application`.

Spec ambiguity resolved: PRD §4 says a draft that fails verification
never reaches the approval queue, while §8 says the card shows the
verification badge or "the specific failure reason" — so a failed
card CAN exist (the badge shows the reason). Resolution: a card may
be built with a failed badge, but :meth:`ApprovalCard.approve`
refuses it. The user must Edit (fix the LaTeX) and re-verify; the
card is never submittable in a failed state.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
class ApprovalError(ValueError):
    """A single-card approval action was refused."""


class BatchApprovalError(ApprovalError):
    """A batch approval was refused; ``problems`` maps card id -> reason."""

    def __init__(self, message: str, problems: dict[str, str]) -> None:
        super().__init__(message)
        self.problems = problems


class DiffNotReviewedError(BatchApprovalError):
    """Batch approval refused because a diff had not been viewed."""


# ---------------------------------------------------------------------------
# Fit-score breakdown (P1 ranking.FitScore shape)
# ---------------------------------------------------------------------------
FIT_DIMENSIONS = ("role", "stack", "proof", "seniority", "logistics", "semantic")


@dataclass
class FitBreakdown:
    """Per-dimension fit-score breakdown for the approval card (PRD §6).

    ``dimensions`` holds the six rubric dimensions (role 15 / stack 20 /
    proof 18 / seniority 20 / logistics 12 / semantic 15, summing to
    100 before caps/multipliers). ``caps_applied`` names the hard caps
    that fired; ``matched_skills`` / ``missing_skills`` name the skill
    evidence. Nothing here is opaque: the card renders this whole
    object.
    """

    total: float
    band: str
    dimensions: dict[str, float] = field(default_factory=dict)
    caps_applied: list[str] = field(default_factory=list)
    semantic_backend: str = "hash-fallback"
    freshness_multiplier: float = 1.0
    feedback_delta: float = 0.0
    llm_delta: float = 0.0
    matched_skills: list[str] = field(default_factory=list)
    missing_skills: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "total": self.total,
            "band": self.band,
            "dimensions": dict(self.dimensions),
            "caps_applied": list(self.caps_applied),
            "semantic_backend": self.semantic_backend,
            "freshness_multiplier": self.freshness_multiplier,
            "feedback_delta": self.feedback_delta,
            "llm_delta": self.llm_delta,
            "matched_skills": list(self.matched_skills),
            "missing_skills": list(self.missing_skills),
        }

    def to_text(self) -> str:
        lines = [f"Fit score: {self.total:.1f} ({self.band})"]
        for dim in FIT_DIMENSIONS:
            if dim in self.dimensions:
                lines.append(f"  {dim}: {self.dimensions[dim]:.1f}")
        if self.caps_applied:
            lines.append(f"  caps applied: {', '.join(self.caps_applied)}")
        if self.matched_skills:
            lines.append(f"  matched skills: {', '.join(self.matched_skills)}")
        if self.missing_skills:
            lines.append(f"  missing skills: {', '.join(self.missing_skills)}")
        if self.semantic_backend != "embedding":
            lines.append(f"  semantic backend: {self.semantic_backend} (degraded)")
        return "\n".join(lines)


def _get(obj, key: str, default=None):
    """Read ``key`` from a dict or an object with that attribute."""
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def fit_breakdown_from_p1(fit_score) -> FitBreakdown:
    """Build a FitBreakdown from a P1 ``FitScore`` (or its dict form).

    Accepts the dataclass itself, ``dataclasses.asdict()`` output, or
    any object/dict carrying the same field names. Raises
    :class:`ApprovalError` when the total is missing — a card must
    never show an invented score.
    """
    total = _get(fit_score, "total")
    if total is None:
        raise ApprovalError("fit score has no total; cannot build an approval card")
    dimensions = _get(fit_score, "dimensions") or {}
    return FitBreakdown(
        total=float(total),
        band=str(_get(fit_score, "band") or ""),
        dimensions={k: float(v) for k, v in dict(dimensions).items()},
        caps_applied=list(_get(fit_score, "caps_applied") or []),
        semantic_backend=str(_get(fit_score, "semantic_backend") or "hash-fallback"),
        freshness_multiplier=float(_get(fit_score, "freshness_multiplier") or 1.0),
        feedback_delta=float(_get(fit_score, "feedback_delta") or 0.0),
        llm_delta=float(_get(fit_score, "llm_delta") or 0.0),
        matched_skills=list(_get(fit_score, "matched_skills") or []),
        missing_skills=list(_get(fit_score, "missing_skills") or []),
    )


# ---------------------------------------------------------------------------
# Diff (P2 tailoring.diff.ResumeDiff.to_dict() shape)
# ---------------------------------------------------------------------------
DIFF_KEYS = ("added", "removed", "moved", "modified")


def diff_from_p2(diff) -> dict:
    """Normalise a P2 diff into the card's dict shape.

    Accepts a ``ResumeDiff`` (via its ``to_dict()``), a dict in that
    shape, or ``None`` (no diff yet — the card records that honestly
    instead of inventing one). The shape is::

        {"added": [...], "removed": [...], "moved": [...],
         "modified": [...], "summary_before": str, "summary_after": str,
         "summary_changed": bool, "keyword_coverage_pct": float,
         "counts": {"added": n, ...}}
    """
    if diff is None:
        return {
            "added": [], "removed": [], "moved": [], "modified": [],
            "summary_before": "", "summary_after": "",
            "summary_changed": False, "keyword_coverage_pct": 0.0,
            "counts": {k: 0 for k in DIFF_KEYS},
        }
    if hasattr(diff, "to_dict"):
        diff = diff.to_dict()
    if not isinstance(diff, dict):
        raise ApprovalError(f"diff must be a ResumeDiff or dict, got {type(diff).__name__}")
    out = {k: list(diff.get(k) or []) for k in DIFF_KEYS}
    out["summary_before"] = str(diff.get("summary_before") or "")
    out["summary_after"] = str(diff.get("summary_after") or "")
    out["summary_changed"] = bool(
        diff.get("summary_changed", out["summary_before"] != out["summary_after"])
    )
    out["keyword_coverage_pct"] = float(diff.get("keyword_coverage_pct") or 0.0)
    counts = diff.get("counts") or {}
    out["counts"] = {k: int(counts.get(k, len(out[k]))) for k in DIFF_KEYS}
    return out


def diff_change_count(diff: dict) -> int:
    """Total number of changes in a normalised diff dict."""
    counts = diff.get("counts") or {}
    return sum(int(counts.get(k, 0)) for k in DIFF_KEYS)


# ---------------------------------------------------------------------------
# Verification badge (P2 TailoringPackage fields)
# ---------------------------------------------------------------------------
VERIFIED_BADGE_TEXT = "PDF verified for ATS text extraction"


@dataclass
class VerificationBadge:
    """The §8 verification badge: verified, or the specific failure reason."""

    passed: bool
    text: str
    failed_assertions: list[str] = field(default_factory=list)
    compiled: bool = False
    compile_tool: str = "none"

    def to_dict(self) -> dict:
        return {
            "passed": self.passed,
            "text": self.text,
            "failed_assertions": list(self.failed_assertions),
            "compiled": self.compiled,
            "compile_tool": self.compile_tool,
        }


def verification_badge_from_p2(package) -> VerificationBadge:
    """Build the badge from a P2 ``TailoringPackage`` (or its dict form).

    Passed -> "PDF verified for ATS text extraction". Failed -> the
    specific reason: the first failing text-layer assertion's detail,
    else the first pipeline reason, else a generic fallback. A failed
    badge never claims verification.
    """
    passed = bool(_get(package, "verification_passed"))
    compiled = bool(_get(package, "compiled"))
    tool = str(_get(package, "compile_tool") or "none")
    if passed:
        # Review fix (7 Dec 2026): a passed badge used to claim "PDF
        # verified" even when no PDF was compiled (simulated extraction
        # on a host without a LaTeX tool). The text now says which it was.
        text = (VERIFIED_BADGE_TEXT if compiled else
                "Text layer verified on simulated extraction "
                "(no PDF compiled on this host)")
        return VerificationBadge(
            passed=True, text=text,
            compiled=compiled, compile_tool=tool,
        )
    failed: list[str] = []
    detail = _get(package, "verification_detail") or []
    for item in detail:
        name = _get(item, "name", "?")
        ok = _get(item, "passed", True)
        if not ok:
            failed.append(f"{name}: {_get(item, 'detail', '')}".strip())
    reasons = list(_get(package, "reasons") or [])
    if failed:
        reason = failed[0]
    elif reasons:
        reason = str(reasons[0])
    elif not compiled:
        reason = "PDF was not compiled (no LaTeX tool available on this host)"
    else:
        reason = "text-layer verification failed (no detail recorded)"
    return VerificationBadge(
        passed=False,
        text=f"Verification failed: {reason}",
        failed_assertions=failed,
        compiled=compiled,
        compile_tool=tool,
    )


# ---------------------------------------------------------------------------
# Cost per application (P0 CostLedger records)
# ---------------------------------------------------------------------------
def cost_for_application(records) -> float:
    """Sum the USD cost of LLM records belonging to one application.

    ``records`` are P0 ``LLMResponse`` objects (or dicts) with a
    ``cost_usd`` field; CLI-backend records carry ``cost_unknown=True``
    and ``cost_usd=0.0`` — they contribute nothing and are never
    counted as API spend. Returns the total rounded to 4 decimals.
    """
    total = 0.0
    for record in records or []:
        total += float(_get(record, "cost_usd") or 0.0)
    return round(total, 4)


# ---------------------------------------------------------------------------
# Posting age
# ---------------------------------------------------------------------------
def posting_age_text(date_posted: str, now: datetime | None = None) -> str:
    """Human posting age from an ISO date ("6h ago", "3d ago", "undated").

    ``date_posted`` is an ISO calendar date (P0 Lead) or ISO datetime.
    Date-only values count as "today" at midnight (D4: feeds that only
    give a day count as today).
    """
    if not date_posted:
        return "undated"
    now = now or datetime.now(timezone.utc)
    try:
        parsed = datetime.fromisoformat(date_posted)
    except ValueError:
        return "undated"
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    delta = now - parsed
    hours = delta.total_seconds() / 3600.0
    if hours < 0:
        return "posted in the future"
    if hours < 1:
        return "under 1h ago"
    if hours < 24:
        return f"{int(hours)}h ago"
    days = int(hours // 24)
    return f"{days}d ago"


# ---------------------------------------------------------------------------
# Approval card
# ---------------------------------------------------------------------------
CARD_STATUSES = ("pending", "approved", "rejected")


@dataclass
class ApprovalDecision:
    """One recorded approval-gate decision (P0 approvals table shape)."""

    card_id: str
    decision: str  # approved | rejected
    reason: str = ""
    decided_at: str = ""  # ISO datetime, UTC

    def __post_init__(self) -> None:
        if self.decision not in ("approved", "rejected"):
            raise ApprovalError(f"unknown approval decision: {self.decision!r}")
        if not self.decided_at:
            self.decided_at = datetime.now(timezone.utc).isoformat()


@dataclass
class ApprovalCard:
    """One application awaiting the user's decision (PRD §8).

    ``diff_viewed`` records whether the user has actually looked at the
    side-by-side diff. It starts False and is set by
    :meth:`mark_diff_viewed`; batch approval refuses any card where it
    is still False. Single-card approve does not require it (the user
    is looking at the card to approve it), but the flag is still
    recorded for the audit trail.
    """

    card_id: str  # lead id (dedup key)
    company: str
    title: str
    location: str = ""
    work_mode: str = ""
    source: str = ""
    source_url: str = ""
    date_posted: str = ""
    fit: FitBreakdown | None = None
    diff: dict = field(default_factory=lambda: diff_from_p2(None))
    cover_letter_preview: str = ""
    resume_latex: str = ""
    cover_letter_latex: str = ""
    verification: VerificationBadge | None = None
    cost_usd: float = 0.0
    status: str = "pending"
    diff_viewed: bool = False
    diff_viewed_at: str = ""
    rejection_reason: str = ""
    decided_at: str = ""

    def __post_init__(self) -> None:
        if self.status not in CARD_STATUSES:
            raise ApprovalError(f"unknown card status: {self.status!r}")
        if self.cost_usd < 0:
            raise ApprovalError("cost_usd must be >= 0")

    # -- presentation ---------------------------------------------------
    @property
    def posting_age(self) -> str:
        return posting_age_text(self.date_posted)

    def job_summary(self) -> dict:
        """The §8 job summary block."""
        return {
            "company": self.company,
            "title": self.title,
            "location": self.location,
            "work_mode": self.work_mode,
            "source": self.source,
            "source_url": self.source_url,
            "date_posted": self.date_posted,
            "posting_age": self.posting_age,
        }

    def to_dict(self) -> dict:
        return {
            "card_id": self.card_id,
            "job_summary": self.job_summary(),
            "fit": self.fit.to_dict() if self.fit else None,
            "diff": self.diff,
            "diff_viewed": self.diff_viewed,
            "cover_letter_preview": self.cover_letter_preview,
            "verification": self.verification.to_dict() if self.verification else None,
            "cost_usd": self.cost_usd,
            "status": self.status,
            "rejection_reason": self.rejection_reason,
            "decided_at": self.decided_at,
        }

    def to_storage_dict(self) -> dict:
        """Full card state for the SQLite store (queue persistence).

        Unlike :meth:`to_dict` (the API presentation shape), this
        keeps everything needed to rebuild the card after a restart —
        including the LaTeX sources, without which Edit-after-restart
        would have nothing to edit, and ``diff_viewed_at``.
        """
        return {
            "card_id": self.card_id,
            "company": self.company,
            "title": self.title,
            "location": self.location,
            "work_mode": self.work_mode,
            "source": self.source,
            "source_url": self.source_url,
            "date_posted": self.date_posted,
            "fit": self.fit.to_dict() if self.fit else None,
            "diff": self.diff,
            "cover_letter_preview": self.cover_letter_preview,
            "resume_latex": self.resume_latex,
            "cover_letter_latex": self.cover_letter_latex,
            "verification": self.verification.to_dict() if self.verification else None,
            "cost_usd": self.cost_usd,
            "status": self.status,
            "diff_viewed": self.diff_viewed,
            "diff_viewed_at": self.diff_viewed_at,
            "rejection_reason": self.rejection_reason,
            "decided_at": self.decided_at,
        }

    @classmethod
    def from_storage_dict(cls, data: dict) -> "ApprovalCard":
        """Rebuild a card from :meth:`to_storage_dict` output.

        Raises :class:`ApprovalError` when the stored dict is missing
        its id or carries an unknown status — the caller (the queue)
        records that and skips the row rather than inventing a card.
        """
        card_id = data.get("card_id")
        if not card_id:
            raise ApprovalError("stored card has no card_id")
        fit_data = data.get("fit")
        fit = FitBreakdown(**fit_data) if isinstance(fit_data, dict) else None
        ver_data = data.get("verification")
        verification = (
            VerificationBadge(**ver_data) if isinstance(ver_data, dict) else None
        )
        return cls(
            card_id=str(card_id),
            company=str(data.get("company") or ""),
            title=str(data.get("title") or ""),
            location=str(data.get("location") or ""),
            work_mode=str(data.get("work_mode") or ""),
            source=str(data.get("source") or ""),
            source_url=str(data.get("source_url") or ""),
            date_posted=str(data.get("date_posted") or ""),
            fit=fit,
            diff=diff_from_p2(data.get("diff")),
            cover_letter_preview=str(data.get("cover_letter_preview") or ""),
            resume_latex=str(data.get("resume_latex") or ""),
            cover_letter_latex=str(data.get("cover_letter_latex") or ""),
            verification=verification,
            cost_usd=float(data.get("cost_usd") or 0.0),
            status=str(data.get("status") or "pending"),
            diff_viewed=bool(data.get("diff_viewed", False)),
            diff_viewed_at=str(data.get("diff_viewed_at") or ""),
            rejection_reason=str(data.get("rejection_reason") or ""),
            decided_at=str(data.get("decided_at") or ""),
        )

    # -- actions --------------------------------------------------------
    def mark_diff_viewed(self) -> None:
        """Record that the user reviewed the side-by-side diff."""
        self.diff_viewed = True
        self.diff_viewed_at = datetime.now(timezone.utc).isoformat()

    def approve(self) -> ApprovalDecision:
        """Approve -> Submit. Refuses when the card is not pending or
        when verification failed (see module docstring: a failed PDF
        must be edited and re-verified, never submitted)."""
        if self.status != "pending":
            raise ApprovalError(
                f"card {self.card_id} is already {self.status}; cannot approve"
            )
        # Review fix (7 Dec 2026): a card with NO badge at all used to be
        # approvable — the check only refused a failing badge. No badge
        # means P2 verification never ran, so approve refuses until it has.
        if self.verification is None:
            raise ApprovalError(
                f"card {self.card_id} cannot be approved: no verification "
                "badge — run the P2 verification first"
            )
        if not self.verification.passed:
            raise ApprovalError(
                f"card {self.card_id} cannot be approved: {self.verification.text}"
            )
        self.status = "approved"
        self.decided_at = datetime.now(timezone.utc).isoformat()
        return ApprovalDecision(
            card_id=self.card_id, decision="approved", decided_at=self.decided_at
        )

    def edit(self) -> dict:
        """Edit: return the LaTeX sources for editing.

        Returns ``{"resume_latex": ..., "cover_letter_latex": ...}``.
        The card stays pending; after editing, the caller re-runs the
        P2 pipeline and calls :meth:`update_materials` with the fresh
        diff / verification before the card can be approved.
        """
        if self.status != "pending":
            raise ApprovalError(
                f"card {self.card_id} is {self.status}; only pending cards can be edited"
            )
        return {
            "resume_latex": self.resume_latex,
            "cover_letter_latex": self.cover_letter_latex,
        }

    def reject(self, reason: str = "") -> ApprovalDecision:
        """Reject with an optional reason (feeds the ranking feedback loop)."""
        if self.status != "pending":
            raise ApprovalError(
                f"card {self.card_id} is already {self.status}; cannot reject"
            )
        self.status = "rejected"
        self.rejection_reason = reason
        self.decided_at = datetime.now(timezone.utc).isoformat()
        return ApprovalDecision(
            card_id=self.card_id, decision="rejected",
            reason=reason, decided_at=self.decided_at,
        )

    def update_materials(
        self,
        *,
        resume_latex: str | None = None,
        cover_letter_latex: str | None = None,
        cover_letter_preview: str | None = None,
        diff=None,
        verification: VerificationBadge | None = None,
        cost_usd: float | None = None,
    ) -> None:
        """Replace the card's materials after an edit + P2 re-run.

        Only pending cards can be updated. Re-verification resets the
        diff-viewed flag: the user must review the new diff before a
        batch approval can include this card again.
        """
        if self.status != "pending":
            raise ApprovalError(
                f"card {self.card_id} is {self.status}; only pending cards can be updated"
            )
        if resume_latex is not None:
            self.resume_latex = resume_latex
        if cover_letter_latex is not None:
            self.cover_letter_latex = cover_letter_latex
        if cover_letter_preview is not None:
            self.cover_letter_preview = cover_letter_preview
        if diff is not None:
            self.diff = diff_from_p2(diff)
            self.diff_viewed = False
            self.diff_viewed_at = ""
        if verification is not None:
            self.verification = verification
        if cost_usd is not None:
            if cost_usd < 0:
                raise ApprovalError("cost_usd must be >= 0")
            self.cost_usd = cost_usd


# ---------------------------------------------------------------------------
# Queue (independent; pending is a first-class state, not an error)
# ---------------------------------------------------------------------------
class ApprovalQueue:
    """The approval queue: cards pile up independently.

    No card blocks another. ``pending()`` is the work list; approved /
    rejected cards stay recorded until explicitly removed.

    Persistence (7 Dec 2026): pass a ``store`` (duck-typed:
    ``load_all() -> list[dict]``, ``save(storage_dict)``,
    ``delete(card_id)`` — see ``hiremeorelse.db.ApprovalCardStore``)
    and every mutation is written through to SQLite, so the queue
    survives a sidecar restart. With no store the queue is RAM-only,
    as before. Stored rows that cannot be rebuilt are skipped and
    recorded in :attr:`load_errors`, never invented.
    """

    def __init__(self, store=None) -> None:
        self._cards: dict[str, ApprovalCard] = {}
        self.store = store
        self.load_errors: list[str] = []
        if store is not None:
            # The queue must never kill startup: a store that cannot be
            # read right now (locked database, transient I/O) leaves
            # the queue empty and records the failure. A corrupt store
            # file is quarantined by the store's own connect path
            # before this runs, so "cannot load" here is never
            # corruption being silently swallowed.
            try:
                stored = store.load_all()
            except Exception as exc:  # noqa: BLE001 - recorded, not raised
                self.load_errors.append(
                    f"queue store failed to load: {exc}")
                stored = []
            for data in stored:
                try:
                    card = ApprovalCard.from_storage_dict(data)
                except (ApprovalError, KeyError, TypeError, ValueError) as exc:
                    self.load_errors.append(
                        f"skipped stored card {data.get('card_id', '?')!r}: {exc}"
                    )
                    continue
                self._cards[card.card_id] = card
            self.load_errors.extend(getattr(store, "load_errors", []) or [])

    def _save(self, card: ApprovalCard) -> None:
        if self.store is not None:
            self.store.save(card.to_storage_dict())

    def _delete(self, card_id: str) -> None:
        if self.store is not None:
            self.store.delete(card_id)

    def add(self, card: ApprovalCard) -> None:
        if card.card_id in self._cards:
            raise ApprovalError(f"card {card.card_id} is already in the queue")
        self._cards[card.card_id] = card
        self._save(card)

    def remove(self, card_id: str) -> None:
        """Drop a card from the queue (and the store, when present)."""
        try:
            del self._cards[card_id]
        except KeyError:
            raise ApprovalError(f"no card {card_id!r} in the queue") from None
        self._delete(card_id)

    def get(self, card_id: str) -> ApprovalCard:
        try:
            return self._cards[card_id]
        except KeyError:
            raise ApprovalError(f"no card {card_id!r} in the queue") from None

    def pending(self) -> list[ApprovalCard]:
        return [c for c in self._cards.values() if c.status == "pending"]

    def decided(self) -> list[ApprovalCard]:
        return [c for c in self._cards.values() if c.status != "pending"]

    def __len__(self) -> int:
        return len(self._cards)

    # -- persisted actions ------------------------------------------------
    # These wrap the card's own methods and write the result through
    # to the store, so a decision made through the queue can never be
    # lost to a restart. Callers that mutate a card directly must call
    # ``save(card)`` themselves (the sidecar uses these methods).

    def save(self, card: ApprovalCard) -> None:
        """Persist one card's current state (after a direct mutation)."""
        if card.card_id not in self._cards:
            raise ApprovalError(f"no card {card.card_id!r} in the queue")
        self._save(card)

    def mark_diff_viewed(self, card_id: str) -> ApprovalCard:
        card = self.get(card_id)
        card.mark_diff_viewed()
        self._save(card)
        return card

    def approve(self, card_id: str) -> ApprovalDecision:
        card = self.get(card_id)
        decision = card.approve()
        self._save(card)
        return decision

    def reject(self, card_id: str, reason: str = "") -> ApprovalDecision:
        card = self.get(card_id)
        decision = card.reject(reason)
        self._save(card)
        return decision

    def update_card(self, card_id: str, **kwargs) -> ApprovalCard:
        """Apply :meth:`ApprovalCard.update_materials` and persist."""
        card = self.get(card_id)
        card.update_materials(**kwargs)
        self._save(card)
        return card

    def approve_batch(self, card_ids: list[str]) -> list[ApprovalDecision]:
        """Batch-approve several cards at once.

        Allowed ONLY after each item's diff has been reviewed: every
        card must have ``diff_viewed=True`` and a passing verification
        badge, and must still be pending. Any failure refuses the
        WHOLE batch (no partial approvals) and reports every problem
        in ``BatchApprovalError.problems``.
        """
        problems: dict[str, str] = {}
        cards: list[ApprovalCard] = []
        for card_id in card_ids:
            try:
                card = self.get(card_id)
            except ApprovalError as exc:
                problems[card_id] = str(exc)
                continue
            cards.append(card)
            if card.status != "pending":
                problems[card_id] = f"card is {card.status}, not pending"
            elif not card.diff_viewed:
                problems[card_id] = "diff has not been reviewed yet"
            elif card.verification is not None and not card.verification.passed:
                problems[card_id] = f"verification failed: {card.verification.text}"
        if problems:
            raise DiffNotReviewedError(
                "batch approval refused; no card was approved", problems
            )
        decisions = [card.approve() for card in cards]
        for card in cards:
            self._save(card)
        return decisions
