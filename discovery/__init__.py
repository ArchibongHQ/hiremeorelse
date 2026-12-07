"""HireMeOrElse — Phase 1: Discovery + Gate.

Owner: Peter Archibong (ArchibongHQ). Licence: AGPL-3.0.

This package is the discovery layer: one adapter per job source, one folder
per source (each adapter is a single module here, with a documented contract),
a deterministic quality gate that runs BEFORE any LLM call, and an
explainable fit ranking.

Contract (every adapter):
    fetch(board, http_get=None) -> list[JobPosting]
    parse(payload, board) -> list[JobPosting]   (pure, no network)

``board`` is a small dict identifying the employer board, e.g.
``{"slug": "stripe"}`` for Greenhouse or
``{"tenant": "nvidia", "shard": "wd5", "site": "NVIDIA"}`` for Workday.
``http_get`` is an injectable callable ``(url, headers=None, data=None,
method="GET") -> bytes`` so tests never touch the network. When omitted,
the stdlib client in :mod:`discovery.http_client` is used.

Sources (Plan v2.0 section 5):
  Tier A (official ATS feeds, no auth): Greenhouse, Lever, Ashby, Workday,
      SmartRecruiters, Workable, Recruitee, Personio, Breezy.
  Tier B (RSS / keyed feeds): RemoteOK, We Work Remotely, Jobicy, Remotive,
      Hacker News "Who is hiring?" (Algolia), JSearch (RapidAPI, keyed).
  Tier D (LinkedIn, Indeed, Glassdoor, ZipRecruiter, Monster, Dice, Otta,
      iCIMS/Taleo): NEVER crawled. Only lawful deep links — see
      :mod:`discovery.linkout`. Any attempt to register a Tier D adapter
      raises :class:`discovery.linkout.TierDGuardError`.
"""

from discovery.models import JobPosting, UserProfile
from discovery import feeds, gate, jsearch, linkout, ranking, registry, scheduler

__all__ = [
    "JobPosting", "UserProfile",
    "feeds", "gate", "jsearch", "linkout", "ranking", "registry", "scheduler",
]
