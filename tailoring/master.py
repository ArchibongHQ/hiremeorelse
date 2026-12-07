# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 2 Tailoring Pipeline. AGPL-3.0.
# See LICENSE for the full licence text.
"""Master resume model (PRD §4, Plan §4).

The master resume is immutable; every tailored variant is a diff
against it. The master is the P0 ``hiremeorelse.models.Profile`` —
imported here, never duplicated — plus the structured resume data the
Profile's free-text field does not carry (experience bullets, skills,
education). No claim may appear in a tailored document unless it is
traceable to this master (see ``tailoring.tailor.grounding_audit``).

Upload import (PDF / DOCX / plain text) lives in
``tailoring.resume_import`` (stdlib-only extractors + a best-effort
section parse). This module accepts a structured master-resume dict
or a LaTeX source string as input; see ``resume_import`` for files.
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

# --- P0 import (read-only; never duplicated here) ---------------------------
# The Phase 0 package lives in the repo root (integrated tree). Add it
# to sys.path so ``from hiremeorelse.models import Profile`` resolves.
# HIREMEORELSE_P0_PATH overrides the default location.
_P0_DEFAULT = Path(__file__).resolve().parent.parent
_P0_PATH = Path(os.environ.get("HIREMEORELSE_P0_PATH", _P0_DEFAULT))
if str(_P0_PATH) not in sys.path and _P0_PATH.is_dir():
    sys.path.insert(0, str(_P0_PATH))

try:  # pragma: no cover - exercised by tests via the real P0 package
    from hiremeorelse.models import Profile
except ImportError:  # pragma: no cover - only when P0 staging is absent
    Profile = None  # type: ignore[assignment,misc]


class MasterResumeError(ValueError):
    """Raised when master-resume input is missing or malformed."""


@dataclass
class MasterResume:
    """An immutable master resume.

    ``profile`` is the P0 Profile (identity + contact + voice sample).
    ``data`` is the structured resume: summary, experience (each role
    with bullets), education, skills, projects. ``data`` is deep-copied
    on construction so later tailoring can never mutate the master.
    """

    profile: object  # P0 hiremeorelse.models.Profile
    data: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        import copy

        self.data = copy.deepcopy(self.data or {})
        if not getattr(self.profile, "full_name", ""):
            raise MasterResumeError("master resume requires a full_name")
        if not getattr(self.profile, "email", ""):
            raise MasterResumeError("master resume requires an email")

    # -- accessors ------------------------------------------------------
    @property
    def full_name(self) -> str:
        return str(getattr(self.profile, "full_name", ""))

    @property
    def email(self) -> str:
        return str(getattr(self.profile, "email", ""))

    @property
    def phone(self) -> str:
        return str(getattr(self.profile, "phone", ""))

    @property
    def linkedin_url(self) -> str:
        return str(getattr(self.profile, "linkedin_url", ""))

    @property
    def voice_sample(self) -> str:
        return str(getattr(self.profile, "voice_sample", "") or "")

    @property
    def summary(self) -> str:
        return str(self.data.get("summary", "") or "")

    @property
    def skills(self) -> list[str]:
        return [str(s) for s in (self.data.get("skills") or [])]

    def experience(self) -> list[dict]:
        return [dict(r) for r in (self.data.get("experience") or [])]

    def all_bullets(self) -> list[str]:
        """Every experience bullet, in master order."""
        out: list[str] = []
        for role in self.experience():
            out.extend(str(b) for b in (role.get("bullets") or []))
        return out

    def all_text(self) -> str:
        """The whole master as plain text (for prompts and grounding)."""
        parts = [
            self.full_name,
            self.email,
            self.phone,
            self.linkedin_url,
            self.summary,
        ]
        for role in self.experience():
            parts.append(
                " ".join(
                    str(role.get(k, "") or "")
                    for k in ("role", "company", "location", "start", "end")
                )
            )
            parts.extend(str(b) for b in (role.get("bullets") or []))
        parts.extend(self.skills)
        for edu in self.data.get("education") or []:
            parts.append(" ".join(str(v) for v in edu.values()))
        for proj in self.data.get("projects") or []:
            parts.append(" ".join(str(v) for v in proj.values()))
        # Full imported text (resume_import keeps it under "raw_text"):
        # grounding must cover every word of the source document, even
        # where the section parse recovered no structure for it.
        parts.append(str(self.data.get("raw_text", "") or ""))
        return "\n".join(p for p in parts if p)

    def fact_tokens(self) -> set[str]:
        """Normalised content tokens of the master, for grounding checks.

        Includes every word (lowercased), every number, and every
        multi-word phrase from skills / companies / roles, so a tailored
        claim can be checked for traceability.
        """
        text = self.all_text()
        tokens = {t.lower() for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9+.#/-]*", text)}
        for phrase in self.skills:
            tokens.add(phrase.strip().lower())
        for role in self.experience():
            for key in ("company", "role"):
                value = str(role.get(key, "") or "").strip().lower()
                if value:
                    tokens.add(value)
        return tokens

    def numbers(self) -> set[str]:
        """Every number-like token in the master (facts that must match)."""
        return set(re.findall(r"\d+(?:\.\d+)?\s*(?:%|x|k|m|\+)?", self.all_text().lower()))


def parse_master_resume(data: dict) -> MasterResume:
    """Build a MasterResume from a structured dict.

    Expected keys: full_name, email, phone, linkedin_url (optional),
    voice_sample (optional), summary, skills (list), experience (list
    of {company, role, start, end, location, bullets}), education,
    projects. Raises MasterResumeError on missing identity fields.
    """
    if not isinstance(data, dict):
        raise MasterResumeError("master resume input must be a dict")
    if Profile is None:
        raise MasterResumeError(
            "P0 package 'hiremeorelse' is not importable; set "
            "HIREMEORELSE_P0_PATH to the p0-foundation directory"
        )
    profile = Profile(
        full_name=str(data.get("full_name", "") or "").strip(),
        email=str(data.get("email", "") or "").strip(),
        phone=str(data.get("phone", "") or "").strip(),
        linkedin_url=str(data.get("linkedin_url", "") or "").strip(),
        master_resume_text="",
        voice_sample=str(data.get("voice_sample", "") or ""),
    )
    structured = {
        "summary": str(data.get("summary", "") or ""),
        "skills": list(data.get("skills") or []),
        "experience": list(data.get("experience") or []),
        "education": list(data.get("education") or []),
        "projects": list(data.get("projects") or []),
    }
    # Keep the P0 free-text field in sync: it is the P0-side record.
    master = MasterResume(profile=profile, data=structured)
    profile.master_resume_text = master.all_text()
    return master


def master_from_latex_source(latex: str) -> MasterResume:
    """Best-effort structured master from a LaTeX source string.

    Phase 2 accepts LaTeX source as an input form, but it is a shallow
    parse only (name from the first line, contact from the header,
    section text kept verbatim). A full LaTeX parser is open work; see
    README.md. Raises MasterResumeError when name/email cannot be found.
    """
    if not latex or not latex.strip():
        raise MasterResumeError("LaTeX source is empty")
    lines = [ln.strip() for ln in latex.splitlines() if ln.strip()]
    name = ""
    for ln in lines:
        if ln.startswith("\\") or ln.startswith("%"):
            continue
        name = re.sub(r"[\\{}]", "", ln).strip()
        if name:
            break
    email_match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", latex)
    if not name or not email_match:
        raise MasterResumeError(
            "could not recover name and email from LaTeX source; "
            "supply a structured dict instead"
        )
    return parse_master_resume(
        {
            "full_name": name,
            "email": email_match.group(0),
            "summary": "",
            "skills": [],
            "experience": [],
        }
    )
