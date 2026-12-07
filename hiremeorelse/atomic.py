# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — atomic file writes. AGPL-3.0.
"""Atomic file writes (stdlib only).

A plain ``Path.write_text`` can leave a half-written file if the process
dies mid-write — and every reader in this codebase treats an unparseable
file as "empty", which silently resets state (submit-once lock, seen
leads, scheduler state, JSearch usage). Writing to a temp file in the
same directory and renaming it over the target makes the update atomic:
a reader sees the old file or the new file, never a torn one.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path


def atomic_write_text(path: str | Path, text: str) -> None:
    """Write ``text`` to ``path`` atomically (tmp file + os.replace + fsync)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def atomic_write_json(path: str | Path, data) -> None:
    """Write ``data`` as JSON to ``path`` atomically."""
    atomic_write_text(path, json.dumps(data, indent=2))
