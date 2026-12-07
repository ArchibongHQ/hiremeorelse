"""Explainable fit ranking — five signals (PRD section 6, Plan v2.0
section 6, R14).

1. Deterministic fit rubric (skill overlap, seniority, location /
   work-mode, salary overlap).
2. Vector similarity — embeddings of the master resume and the JD.
   The embedding function is an injected callable; when no real
   embedder is available the module degrades honestly to a labelled
   hash fallback (``semantic_backend="hash-fallback"``) and says so in
   the result. LanceDB storage is optional and NOT required here —
   this module scores in memory; persistence is the caller's job.
3. Freshness boost — postings under 24h old get a multiplier.
4. User feedback loop — thumbs up/down, idempotent, max delta ±18.
5. Optional LLM evaluation — only for high-scoring leads, clamped to
   hard caps.

Weights (JustHireMe ``scoring_engine.py``, software): role 15 / stack
20 / proof 18 / seniority 20 / logistics 12 / semantic 15 (sum 100).
Hard caps: wrong-field 15, seniority 30/38/45/48, stack 42/52, thin 68.
Bands: 90–100 excellent, 76–89 strong / worth tailoring, 60–75
plausible, 40–59 weak, 0–39 wrong field. Tailor bar 76, show bar 45.

The approval UI must be able to show the breakdown — so :func:`score`
returns per-dimension scores, the caps applied, and the feedback/LLM
deltas, not just a total.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from discovery.gate import freshness_ring
from discovery.models import JobPosting, UserProfile, utcnow

# --- weights (sum 100) -------------------------------------------------
WEIGHTS = {
    "role": 15,
    "stack": 20,
    "proof": 18,
    "seniority": 20,
    "logistics": 12,
    "semantic": 15,
}

# --- bands / bars ------------------------------------------------------
TAILOR_BAR = 76
SHOW_BAR = 45
BANDS = (
    (90, "excellent"),
    (76, "strong"),
    (60, "plausible"),
    (40, "weak"),
    (0, "wrong field"),
)

# --- hard caps ---------------------------------------------------------
CAP_WRONG_FIELD = 15
CAP_SENIORITY_SEVERE = 30
CAP_SENIORITY_MODERATE = 38
CAP_SENIORITY_MILD = 45
CAP_SENIORITY_SLIGHT = 48
CAP_STACK_NONE = 42
CAP_STACK_ONE = 52
CAP_THIN = 68

# --- freshness / feedback / LLM ----------------------------------------
FRESH_MULTIPLIER = 1.10   # postings under 24h old
FEEDBACK_MAX_DELTA = 18   # max |delta| from the feedback loop
FEEDBACK_STEP = 9         # one thumb up/down moves the score by 9
LLM_MAX_DELTA = 5         # LLM evaluation may move the score at most ±5
LLM_MIN_TOTAL = 60        # LLM eval only runs for high-scoring leads

EMBEDDING_DIM = 384       # all-MiniLM-L6-v2 dimension (hash fallback matches it)


def band_for(total: float) -> str:
    """Band label for a total score (PRD section 6)."""
    for floor, label in BANDS:
        if total >= floor:
            return label
    return "wrong field"


def _word_set(text: str) -> set[str]:
    # Tokens are alphanumerics with internal +/# (c++, c#). Trailing
    # punctuation (".", ",", ";", ":") is NOT part of a token, so
    # "Postgres." at the end of a sentence still matches the skill
    # "postgres".
    return set(re.findall(r"[a-z0-9]+(?:[+#][a-z0-9]+)*", text.lower()))


def _matched_terms(terms: list[str], text: str) -> list[str]:
    """Terms from ``terms`` present in ``text`` (word/phrase match)."""
    lowered = text.lower()
    words = _word_set(text)
    matched = []
    for term in terms:
        term = term.strip().lower()
        if not term:
            continue
        if " " in term:
            if term in lowered:
                matched.append(term)
        elif term in words:
            matched.append(term)
    return matched


# --- semantic similarity -----------------------------------------------
def hash_embedding(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """Deterministic hash fallback embedding (DEGRADED — labelled).

    A hashed bag-of-words: each word hashes to one of ``dim`` buckets.
    Same text always gives the same vector, so it is usable for
    relative comparison, but it is NOT a semantic embedding — it cannot
    see synonyms or meaning. Any result produced with it carries
    ``semantic_backend="hash-fallback"`` so the UI can label it honestly.
    """
    vector = [0.0] * dim
    for word in _word_set(text):
        bucket = int(hashlib.md5(word.encode("utf-8")).hexdigest(), 16) % dim
        vector[bucket] += 1.0
    norm = math.sqrt(sum(v * v for v in vector))
    if norm == 0:
        return vector
    return [v / norm for v in vector]


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity in [-1, 1]; 0 when either vector is empty."""
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))


EmbeddingFn = Callable[[str], list[float]]


@dataclass
class FitScore:
    """Explainable fit score for one posting (approval UI shows this)."""

    lead_id: str
    total: float
    band: str
    dimensions: dict[str, float]     # role/stack/proof/seniority/logistics/semantic
    caps_applied: list[str] = field(default_factory=list)
    semantic_backend: str = "hash-fallback"  # "embedding" | "hash-fallback" | "none"
    freshness_multiplier: float = 1.0
    freshness_ring: int | None = None
    feedback_delta: float = 0.0
    llm_delta: float = 0.0
    matched_skills: list[str] = field(default_factory=list)
    missing_skills: list[str] = field(default_factory=list)

    @property
    def tailor(self) -> bool:
        """At or above the tailor bar (76): worth tailoring."""
        return self.total >= TAILOR_BAR

    @property
    def show(self) -> bool:
        """At or above the show bar (45): worth showing the user."""
        return self.total >= SHOW_BAR


def _role_score(posting: JobPosting, profile: UserProfile) -> float:
    """Role dimension (15): title/role-keyword overlap."""
    if not profile.role_keywords:
        return WEIGHTS["role"] * 0.5
    title_words = _word_set(posting.title)
    haystack = f"{posting.title} {posting.description}".lower()
    matched = _matched_terms(profile.role_keywords, haystack)
    if not matched:
        return 0.0
    # Full marks when a role keyword appears in the title itself.
    title_hits = [k for k in matched if k in title_words or k in posting.title.lower()]
    base = WEIGHTS["role"] * (len(matched) / len(profile.role_keywords))
    if title_hits:
        base = max(base, WEIGHTS["role"] * 0.8)
    return min(WEIGHTS["role"], base)


def _stack_score(posting: JobPosting, profile: UserProfile) -> tuple[float, list[str], list[str]]:
    """Stack dimension (20): skill overlap between profile and JD."""
    if not profile.skills:
        return WEIGHTS["stack"] * 0.5, [], []
    text = f"{posting.title} {posting.description}"
    matched = _matched_terms(profile.skills, text)
    missing = [s for s in profile.skills if s not in matched]
    return WEIGHTS["stack"] * (len(matched) / len(profile.skills)), matched, missing


def _proof_score(posting: JobPosting, profile: UserProfile, matched_skills: list[str]) -> float:
    """Proof dimension (18): depth of matching evidence.

    Heuristic: the more distinct evidence terms (skills + role terms)
    the JD names, the more of the user's record it can draw on. 5+
    matched terms is full marks.
    """
    terms = profile.evidence_terms or profile.skills
    if not terms:
        return WEIGHTS["proof"] * 0.5
    text = f"{posting.title} {posting.description}"
    matched = _matched_terms(terms, text)
    # Count distinct matched evidence terms, capped at 5 for full marks.
    depth = min(len(matched), 5)
    return WEIGHTS["proof"] * (depth / 5)


def _seniority_score(posting: JobPosting, profile: UserProfile) -> tuple[float, int]:
    """Seniority dimension (20). Returns (score, level_gap).

    Exact match 20, adjacent level 14, two levels away 6, further 0.
    ``level_gap`` drives the seniority hard cap.
    """
    from discovery.gate import title_seniority
    from discovery.models import SENIORITY_ORDER

    level = title_seniority(posting.title)
    if level is None:
        return WEIGHTS["seniority"] * 0.6, 0
    gap = abs(SENIORITY_ORDER.index(level) - SENIORITY_ORDER.index(profile.seniority))
    if gap == 0:
        return 20.0, 0
    if gap == 1:
        return 14.0, 1
    if gap == 2:
        return 6.0, 2
    return 0.0, gap


def _logistics_score(posting: JobPosting, profile: UserProfile) -> float:
    """Logistics dimension (12): location 6 + work-mode 6."""
    score = 0.0
    # Location: 6 if a preferred location appears in the posting location
    # (or the user accepts anywhere / the posting is remote).
    if not profile.locations:
        score += 3.0
    else:
        loc = posting.location.lower()
        if any(pref in loc for pref in profile.locations):
            score += 6.0
        elif "remote" in loc or posting.work_mode == "remote":
            score += 3.0
    # Work mode: 6 for an exact preferred mode, 3 for unknown, 0 for a clash.
    if not profile.work_modes:
        score += 3.0
    elif posting.work_mode in profile.work_modes:
        score += 6.0
    elif posting.work_mode == "unknown":
        score += 3.0
    return score


def _salary_overlap(posting: JobPosting, profile: UserProfile) -> bool:
    """True when a published salary range overlaps the user's range.

    Salary parsing is best-effort (numbers in salary_raw); unparseable
    or unpublished salary is neutral (True — no penalty).
    """
    if profile.salary_min is None and profile.salary_max is None:
        return True
    numbers = [float(n.replace(",", "")) for n in re.findall(r"[\d,]{3,}", posting.salary_raw or "")]
    if not numbers:
        return True
    low, high = min(numbers), max(numbers)
    if profile.salary_min is not None and high < profile.salary_min:
        return False
    if profile.salary_max is not None and low > profile.salary_max:
        return False
    return True


def _semantic_score(posting: JobPosting, profile: UserProfile,
                    embed: EmbeddingFn | None,
                    resume_text: str) -> tuple[float, str]:
    """Semantic dimension (15): cosine similarity resume <-> JD.

    ``embed`` is an injected callable (e.g. a local ONNX MiniLM model).
    Without one, the labelled hash fallback is used. ``resume_text`` is
    the master resume text; when empty, semantic scores 0 with backend
    ``"none"``.
    """
    if not resume_text.strip():
        return 0.0, "none"
    jd_text = f"{posting.title}\n{posting.description}"
    if embed is None:
        backend = "hash-fallback"
        resume_vec = hash_embedding(resume_text)
        jd_vec = hash_embedding(jd_text)
    else:
        backend = "embedding"
        resume_vec = embed(resume_text)
        jd_vec = embed(jd_text)
    similarity = cosine(resume_vec, jd_vec)
    return WEIGHTS["semantic"] * max(0.0, similarity), backend


def score(posting: JobPosting, profile: UserProfile,
          resume_text: str = "",
          embed: EmbeddingFn | None = None,
          llm_eval: Callable[[JobPosting, UserProfile], float] | None = None,
          feedback_delta: float = 0.0,
          now: datetime | None = None) -> FitScore:
    """Score one posting. Returns the full breakdown.

    ``llm_eval`` is an optional callable returning 0–10 ("would this
    user realistically apply?"). It runs only when the pre-LLM total is
    at or above ``LLM_MIN_TOTAL`` (60) and its effect is clamped to
    ±5 points. ``feedback_delta`` is the stored thumbs up/down delta
    for this lead (clamped to ±18 by the caller / FeedbackStore).
    """
    now = now or utcnow()
    role = _role_score(posting, profile)
    stack, matched, missing = _stack_score(posting, profile)
    proof = _proof_score(posting, profile, matched)
    seniority, seniority_gap = _seniority_score(posting, profile)
    logistics = _logistics_score(posting, profile)
    semantic, backend = _semantic_score(posting, profile, embed, resume_text)

    dimensions = {
        "role": round(role, 2),
        "stack": round(stack, 2),
        "proof": round(proof, 2),
        "seniority": round(seniority, 2),
        "logistics": round(logistics, 2),
        "semantic": round(semantic, 2),
    }
    total = sum(dimensions.values())

    # --- freshness boost (<24h multiplier) ------------------------------
    # Applied BEFORE the hard caps so a cap is a cap: no capped total
    # can be lifted above its cap by the freshness multiplier.
    ring = freshness_ring(posting, now)
    multiplier = FRESH_MULTIPLIER if ring == 0 else 1.0
    total = min(100.0, total * multiplier)

    # --- hard caps (applied in order; each records its name) ----------
    caps: list[str] = []
    if role == 0 and semantic < 3.0:
        total = min(total, CAP_WRONG_FIELD)
        caps.append("wrong_field_15")
    if seniority_gap >= 3:
        total = min(total, CAP_SENIORITY_SEVERE)
        caps.append("seniority_30")
    elif seniority_gap == 2:
        total = min(total, CAP_SENIORITY_MODERATE)
        caps.append("seniority_38")
    elif seniority_gap == 1 and seniority < 14:
        total = min(total, CAP_SENIORITY_MILD)
        caps.append("seniority_45")
    if len(matched) == 0 and profile.skills:
        total = min(total, CAP_STACK_NONE)
        caps.append("stack_42")
    elif len(matched) == 1 and profile.skills:
        total = min(total, CAP_STACK_ONE)
        caps.append("stack_52")
    if posting.words < 250:
        total = min(total, CAP_THIN)
        caps.append("thin_68")
    if not _salary_overlap(posting, profile):
        total = min(total, 60.0)
        caps.append("salary_no_overlap_60")

    # --- feedback loop (idempotent, max delta ±18) ----------------------
    feedback_delta = max(-FEEDBACK_MAX_DELTA, min(FEEDBACK_MAX_DELTA, feedback_delta))
    total = max(0.0, min(100.0, total + feedback_delta))

    # --- optional LLM evaluation (high-scoring leads only, clamped) -----
    llm_delta = 0.0
    if llm_eval is not None and total >= LLM_MIN_TOTAL:
        raw = llm_eval(posting, profile)
        raw = max(0.0, min(10.0, raw))
        llm_delta = max(-LLM_MAX_DELTA, min(LLM_MAX_DELTA, (raw - 5.0)))
        total = max(0.0, min(100.0, total + llm_delta))

    total = round(total, 2)
    return FitScore(
        lead_id=posting.id,
        total=total,
        band=band_for(total),
        dimensions=dimensions,
        caps_applied=caps,
        semantic_backend=backend,
        freshness_multiplier=multiplier,
        freshness_ring=ring,
        feedback_delta=feedback_delta,
        llm_delta=llm_delta,
        matched_skills=matched,
        missing_skills=missing,
    )


class FeedbackStore:
    """Thumbs up/down feedback, idempotent, max delta ±18 per lead.

    Stored as JSON ``{lead_id: {"direction": "up"|"down", "delta": n}}``
    under the state directory. Applying the same direction twice is a
    no-op; switching direction replaces the delta (it does not stack).
    The delta for a lead is ±9 per thumb, clamped to ±18 overall.
    """

    def __init__(self, path: str | Path | None = None):
        default = Path("~/.hiremeorelse").expanduser() / "feedback.json"
        self.path = Path(path) if path else default

    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text())
        except (OSError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2))

    def apply(self, lead_id: str, direction: str) -> float:
        """Record a thumb (``"up"``/``"down"``). Returns the lead's delta.

        Idempotent: repeating the same direction returns the same delta.
        """
        if direction not in ("up", "down"):
            raise ValueError("direction must be 'up' or 'down'")
        data = self._load()
        entry = data.get(lead_id, {"direction": None, "delta": 0.0})
        if entry.get("direction") == direction:
            return float(entry["delta"])
        delta = FEEDBACK_STEP if direction == "up" else -FEEDBACK_STEP
        delta = max(-FEEDBACK_MAX_DELTA, min(FEEDBACK_MAX_DELTA, delta))
        data[lead_id] = {"direction": direction, "delta": delta}
        self._save(data)
        return delta

    def delta_for(self, lead_id: str) -> float:
        """Current feedback delta for a lead (0 when none recorded)."""
        entry = self._load().get(lead_id)
        return float(entry["delta"]) if entry else 0.0

    def remove(self, lead_id: str) -> None:
        """Withdraw feedback for a lead."""
        data = self._load()
        if lead_id in data:
            del data[lead_id]
            self._save(data)
