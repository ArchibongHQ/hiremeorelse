# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 2 Tailoring Pipeline. AGPL-3.0.
"""Tailoring pipeline (PRD §7): JD analysis, resume tailoring, cover
letter, writing layer, drafter–reviewer loop, LaTeX compile +
``pdftotext`` verification, and master-vs-tailored diff.

Stdlib Python only. The LLM client is always injected (P0
``hiremeorelse.llm.LLMClient``); no real provider is ever instantiated
here. The master resume is the P0 ``hiremeorelse.models.Profile`` —
imported, never duplicated (see ``tailoring.master``).
"""

from .master import MasterResume, MasterResumeError, parse_master_resume
from .resume_import import import_master_resume, master_from_text

__version__ = "0.1.0"
__all__ = ["__version__", "MasterResume", "MasterResumeError",
           "parse_master_resume", "import_master_resume",
           "master_from_text"]
