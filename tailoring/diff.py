# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 2 Tailoring Pipeline. AGPL-3.0.
"""Side-by-side diff: master resume vs tailored resume (PRD §8).

Structured output the approval UI can render: additions, removals,
moves (bullets reordered), and modified bullets (word-level diff),
plus the summary change. The master is never mutated; the diff is
computed from the two bullet lists.
"""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field

from .master import MasterResume


@dataclass
class BulletChange:
    kind: str  # added | removed | moved | modified
    before: str = ""
    after: str = ""
    detail: str = ""


@dataclass
class ResumeDiff:
    added: list[BulletChange] = field(default_factory=list)
    removed: list[BulletChange] = field(default_factory=list)
    moved: list[BulletChange] = field(default_factory=list)
    modified: list[BulletChange] = field(default_factory=list)
    summary_before: str = ""
    summary_after: str = ""
    keyword_coverage_pct: float = 0.0

    def to_dict(self) -> dict:
        def _items(items: list[BulletChange]) -> list[dict]:
            return [
                {"kind": c.kind, "before": c.before, "after": c.after, "detail": c.detail}
                for c in items
            ]

        return {
            "added": _items(self.added),
            "removed": _items(self.removed),
            "moved": _items(self.moved),
            "modified": _items(self.modified),
            "summary_before": self.summary_before,
            "summary_after": self.summary_after,
            "summary_changed": self.summary_before != self.summary_after,
            "keyword_coverage_pct": self.keyword_coverage_pct,
            "counts": {
                "added": len(self.added),
                "removed": len(self.removed),
                "moved": len(self.moved),
                "modified": len(self.modified),
            },
        }

    def to_text(self) -> str:
        lines = ["Master vs tailored resume diff:"]
        if self.summary_before != self.summary_after:
            lines.append(f"Summary:\n  - {self.summary_before}\n  + {self.summary_after}")
        for change in self.moved:
            lines.append(f"Moved (reordered): {change.after} [{change.detail}]")
        for change in self.modified:
            lines.append(f"Modified:\n  - {change.before}\n  + {change.after}")
        for change in self.added:
            lines.append(f"Added: {change.after}")
        for change in self.removed:
            lines.append(f"Removed: {change.before}")
        if len(lines) == 1:
            lines.append("(no changes)")
        return "\n".join(lines)


def _word_diff(before: str, after: str) -> str:
    """Compact word-level diff: [-removed-] [+added+]."""
    sm = difflib.SequenceMatcher(a=before.split(), b=after.split(), autojunk=False)
    parts = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            parts.extend(before.split()[i1:i2])
        elif tag == "delete":
            parts.append("[-" + " ".join(before.split()[i1:i2]) + "-]")
        elif tag == "insert":
            parts.append("[+" + " ".join(after.split()[j1:j2]) + "+]")
        elif tag == "replace":
            parts.append("[-" + " ".join(before.split()[i1:i2]) + "-]")
            parts.append("[+" + " ".join(after.split()[j1:j2]) + "+]")
    return " ".join(parts)


def diff_resumes(
    master: MasterResume,
    tailored_experience: list[dict],
    tailored_summary: str,
    keyword_coverage_pct: float = 0.0,
) -> ResumeDiff:
    """Diff the master against a tailored variant."""
    master_bullets = master.all_bullets()
    tailored_bullets = [
        str(b) for role in tailored_experience for b in (role.get("bullets") or [])
    ]
    diff = ResumeDiff(
        summary_before=master.summary,
        summary_after=tailored_summary,
        keyword_coverage_pct=keyword_coverage_pct,
    )
    master_index = {b: i for i, b in enumerate(master_bullets)}
    tailored_index = {b: i for i, b in enumerate(tailored_bullets)}

    # Exact matches that changed position are moves.
    for bullet in tailored_bullets:
        if bullet in master_index and master_index[bullet] != tailored_index[bullet]:
            diff.moved.append(
                BulletChange(
                    "moved", before=bullet, after=bullet,
                    detail=f"position {master_index[bullet]} -> {tailored_index[bullet]}",
                )
            )
    # Only bullets absent from the other list can be added, removed or
    # modified. A pure reorder is moves, never removals/additions.
    master_set = set(master_bullets)
    tailored_set = set(tailored_bullets)
    unmatched_before = [b for b in master_bullets if b not in tailored_set]
    unmatched_after = [b for b in tailored_bullets if b not in master_set]
    used_after: set[str] = set()
    for before in unmatched_before:
        best = None
        best_ratio = 0.0
        for after in unmatched_after:
            if after in used_after:
                continue
            ratio = difflib.SequenceMatcher(
                a=before.split(), b=after.split(), autojunk=False
            ).ratio()
            if ratio > best_ratio:
                best, best_ratio = after, ratio
        if best is not None and best_ratio >= 0.5:
            used_after.add(best)
            diff.modified.append(
                BulletChange("modified", before=before, after=best,
                             detail=_word_diff(before, best))
            )
        else:
            diff.removed.append(BulletChange("removed", before=before))
    for after in unmatched_after:
        if after not in used_after:
            diff.added.append(BulletChange("added", after=after))
    return diff
