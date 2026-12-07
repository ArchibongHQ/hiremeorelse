# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 3 Approval Interface + Submission Engine. AGPL-3.0.
"""Phase 3: approval interface + tiered submission engine (PRD §8–§10).

- :mod:`approval.approval` — approval cards, queue, batch approval.
- :mod:`approval.submission` — autonomy ladder, tiers, safeguards,
  browser-driver protocol + fake driver, SMTP email submission.
- :mod:`approval.handoff` — graceful handoff (manual submission).
- :mod:`approval.tracker_updates` — tracker status wiring (PRD §10).
"""

from .approval import (
    ApprovalCard,
    ApprovalDecision,
    ApprovalQueue,
    FitBreakdown,
    VerificationBadge,
    cost_for_application,
    diff_from_p2,
    fit_breakdown_from_p1,
    verification_badge_from_p2,
)
from .handoff import HandoffRecord, perform_handoff, pre_download_pdf
from .submission import (
    FakeDriver,
    RateLimiter,
    ReliabilityFlags,
    SubmissionEngine,
    SubmissionLog,
    SubmissionOutcome,
    SubmissionRequest,
    SubmitAuthorization,
    SubmitOnceLock,
    authorize_auto_submit,
    authorize_submit,
    decide_auto_submit,
    default_lock_path,
    enable_autonomy,
    enable_tier_a_after_proof,
    open_ashby_gate,
    send_email_application,
    tier_for_source,
)
from .enqueue import EnqueueRefused, build_card_from_package, card_from_payload, enqueue_package
from .tracker_updates import (
    STATUSES,
    mark_approved,
    mark_awaiting_approval,
    mark_manual_submission_required,
    mark_rejected,
    mark_submitted,
    new_tracker_row,
    transition_status,
)

__all__ = [
    "ApprovalCard",
    "ApprovalDecision",
    "ApprovalQueue",
    "EnqueueRefused",
    "FakeDriver",
    "FitBreakdown",
    "HandoffRecord",
    "RateLimiter",
    "ReliabilityFlags",
    "STATUSES",
    "SubmissionEngine",
    "SubmissionLog",
    "SubmissionOutcome",
    "SubmissionRequest",
    "SubmitAuthorization",
    "SubmitOnceLock",
    "VerificationBadge",
    "authorize_auto_submit",
    "authorize_submit",
    "build_card_from_package",
    "card_from_payload",
    "cost_for_application",
    "decide_auto_submit",
    "default_lock_path",
    "diff_from_p2",
    "enable_autonomy",
    "enable_tier_a_after_proof",
    "enqueue_package",
    "fit_breakdown_from_p1",
    "mark_approved",
    "mark_awaiting_approval",
    "mark_manual_submission_required",
    "mark_rejected",
    "mark_submitted",
    "new_tracker_row",
    "open_ashby_gate",
    "perform_handoff",
    "pre_download_pdf",
    "send_email_application",
    "tier_for_source",
    "transition_status",
    "verification_badge_from_p2",
]
