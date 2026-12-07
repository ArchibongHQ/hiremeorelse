# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — pipeline -> approval queue wiring. AGPL-3.0.
"""Enqueue tailored applications into the approval queue (PRD §7-§8).

This is the missing link the production path needed: the P2 tailoring
pipeline produced ``ready_for_approval`` packages and nothing ever
turned them into approval cards — the queue stayed empty while
finished drafts piled up nowhere. :func:`enqueue_package` builds the
card (fit breakdown, diff, verification badge, cost per application)
and adds it to the queue, which persists it (see
:mod:`approval.approval`).

Only ``ready_for_approval`` packages are enqueued (PRD §4: a draft
that fails verification never reaches the queue). Anything else —
``manual_review`` (reviewer still failing, deterministic fallback) or
``failed`` (budget cap, JD error) — is refused with the reason, so a
broken draft can never slip into the queue silently.

The HTTP side is ``POST /api/v1/approvals/enqueue`` on the sidecar:
the pipeline runner (a script, cron job, or agent driving the run)
POSTs the package JSON; the sidecar enqueues it and marks the tracker
row "Awaiting Approval". :func:`card_from_payload` maps that JSON to
a card. Nothing here imports the P1/P2 packages — shapes are
duck-typed, as in :mod:`approval.approval` — so the enqueue path
keeps working if their internals move.
"""

from __future__ import annotations

from .approval import (
    ApprovalCard,
    ApprovalError,
    ApprovalQueue,
    cost_for_application,
    diff_from_p2,
    fit_breakdown_from_p1,
    verification_badge_from_p2,
)


class EnqueueRefused(ApprovalError):
    """A package was refused for the queue (not ready, or bad payload)."""


def _get(obj, key: str, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _cover_letter_preview(package, cover_letter_latex: str) -> str:
    """Plain-text cover-letter preview from the package LaTeX.

    The caller may pass a preview explicitly; otherwise the LaTeX is
    rendered to text with the P2 helper (lazy import — approval stays
    importable without tailoring). When neither is available the
    preview is honestly empty, never invented.
    """
    if not cover_letter_latex:
        return ""
    try:
        from tailoring.templates import latex_to_text
    except ImportError:
        return ""
    try:
        return latex_to_text(cover_letter_latex).strip()
    except Exception:  # noqa: BLE001 - a preview failure must not block enqueue
        return ""


def build_card_from_package(
    *,
    card_id: str,
    company: str,
    title: str,
    location: str = "",
    work_mode: str = "",
    source: str = "",
    source_url: str = "",
    date_posted: str = "",
    fit=None,
    package,
    cost_records=None,
    cover_letter_preview: str | None = None,
) -> ApprovalCard:
    """Build an :class:`ApprovalCard` from a P2 ``TailoringPackage``.

    ``package`` is a ``TailoringPackage`` or a dict in its shape
    (``status``, ``resume_latex``, ``cover_letter_latex``, ``diff``,
    ``verification_passed``, ``verification_detail``, ``compiled``,
    ``compile_tool``, ``reasons``). ``fit`` is a P1 ``FitScore`` or
    its dict form (optional — a card without a fit score records that
    honestly as ``fit=None``). ``cost_records`` are P0 ``LLMResponse``
    records (or dicts with ``cost_usd``); CLI-backend records cost
    nothing and are never counted as API spend.
    """
    if not card_id:
        raise EnqueueRefused("cannot enqueue a card without a card id")
    if not company or not title:
        raise EnqueueRefused(
            "cannot enqueue a card without a company and title")
    status = _get(package, "status")
    if status != "ready_for_approval":
        reasons = list(_get(package, "reasons") or [])
        detail = f": {'; '.join(reasons)}" if reasons else ""
        raise EnqueueRefused(
            f"package for {card_id} is {status or 'missing a status'}, "
            f"not ready_for_approval{detail} — fix it, do not queue it"
        )
    resume_latex = str(_get(package, "resume_latex") or "")
    letter_latex = str(_get(package, "cover_letter_latex") or "")
    preview = (
        cover_letter_preview
        if cover_letter_preview is not None
        else _cover_letter_preview(package, letter_latex)
    )
    return ApprovalCard(
        card_id=str(card_id),
        company=str(company),
        title=str(title),
        location=str(location or ""),
        work_mode=str(work_mode or ""),
        source=str(source or ""),
        source_url=str(source_url or ""),
        date_posted=str(date_posted or ""),
        fit=fit_breakdown_from_p1(fit) if fit is not None else None,
        diff=diff_from_p2(_get(package, "diff")),
        cover_letter_preview=str(preview or ""),
        resume_latex=resume_latex,
        cover_letter_latex=letter_latex,
        verification=verification_badge_from_p2(package),
        cost_usd=cost_for_application(cost_records),
    )


def enqueue_package(queue: ApprovalQueue, **kwargs) -> ApprovalCard:
    """Build a card from a tailoring package and add it to ``queue``.

    Keyword arguments are :func:`build_card_from_package`'s. Raises
    :class:`EnqueueRefused` when the package is not ready, and
    :class:`ApprovalError` when the card is already queued.
    """
    card = build_card_from_package(**kwargs)
    queue.add(card)
    return card


def card_from_payload(payload: dict) -> ApprovalCard:
    """Build a card from the sidecar enqueue endpoint's JSON body::

        {"lead": {"card_id"|"id", "company", "title", "location",
                  "work_mode", "source", "source_url", "date_posted",
                  "fit": {...}|null},
         "package": {"status": "ready_for_approval", ...},
         "cost_records": [{"cost_usd": 0.046}, ...]}

    Raises :class:`EnqueueRefused` on a missing section or a package
    that is not ready. ``lead.fit`` is optional.
    """
    if not isinstance(payload, dict):
        raise EnqueueRefused("enqueue body must be a JSON object")
    lead = payload.get("lead")
    if not isinstance(lead, dict):
        raise EnqueueRefused("enqueue body needs a 'lead' object")
    package = payload.get("package")
    if package is None:
        raise EnqueueRefused("enqueue body needs a 'package' object")
    card_id = lead.get("card_id") or lead.get("id") or ""
    return build_card_from_package(
        card_id=str(card_id),
        company=str(lead.get("company") or ""),
        title=str(lead.get("title") or ""),
        location=str(lead.get("location") or ""),
        work_mode=str(lead.get("work_mode") or ""),
        source=str(lead.get("source") or ""),
        source_url=str(lead.get("source_url") or lead.get("apply_url") or ""),
        date_posted=str(lead.get("date_posted") or ""),
        fit=lead.get("fit"),
        package=package,
        cost_records=payload.get("cost_records"),
        cover_letter_preview=payload.get("cover_letter_preview"),
    )
