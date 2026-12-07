# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 1 Discovery. AGPL-3.0.
"""LanceDB vector store for ranked leads (PRD §6; Plan §6, R3).

Stores the real 384-dim embeddings produced by
:mod:`discovery.embeddings` alongside the lead id and the text that
was embedded, so ranking can retrieve similar leads without
re-embedding everything on every run. The store is local only
(``~/.hiremeorelse/vectors.lancedb/`` by default, or
``$HIREMEORELSE_VECTOR_DIR``) — no hosted vector database, no API key.

``lancedb`` is an optional dependency (``pip install
hiremeorelse[vector]``). When it is missing, :func:`vector_store_available`
reports that honestly and :class:`VectorStore` raises ``RuntimeError``
on construction — the ranking path in :mod:`discovery.ranking` scores
in memory and never needs this store, so nothing is faked to cover
its absence.
"""

from __future__ import annotations

import os
from pathlib import Path

from discovery.ranking import EMBEDDING_DIM

TABLE_NAME = "leads"


def default_vector_dir() -> Path:
    """Where the LanceDB store lives (env override first)."""
    env = os.environ.get("HIREMEORELSE_VECTOR_DIR")
    if env:
        return Path(env).expanduser()
    return Path("~/.hiremeorelse/vectors.lancedb").expanduser()


def vector_store_available() -> tuple[bool, str]:
    """(True, "") when ``lancedb`` imports, else (False, why)."""
    try:
        import lancedb  # noqa: F401
    except ImportError:
        return False, "lancedb is not installed (pip install hiremeorelse[vector])"
    return True, ""


def _sql_literal(value: str) -> str:
    """One SQL string literal for a LanceDB ``where`` filter.

    Doubles embedded single quotes (standard SQL escaping): without
    it a quote in ``lead_id`` breaks or alters the predicate. Lead
    IDs are app-generated, not user input, so this is defence in
    depth — but an unescaped interpolation is still a bug.
    """
    return "'" + str(value).replace("'", "''") + "'"


class VectorStore:
    """Thin wrapper over a LanceDB table of lead embeddings.

    One row per lead: ``lead_id`` (the dedup id from the scheduler),
    ``text`` (title + description, the text that was embedded) and
    ``vector`` (384 floats). Adding a lead that already exists replaces
    its row (upsert on ``lead_id``) so re-runs do not duplicate rows.
    """

    def __init__(self, path: Path | str | None = None):
        try:
            import lancedb
            from lancedb.pydantic import LanceModel, Vector
        except ImportError as exc:
            raise RuntimeError(
                "lancedb is not installed (pip install hiremeorelse[vector])"
            ) from exc
        self.path = Path(path).expanduser() if path else default_vector_dir()
        self.path.parent.mkdir(parents=True, exist_ok=True)

        class LeadVector(LanceModel):
            lead_id: str
            text: str
            vector: Vector(EMBEDDING_DIM)

        self._schema = LeadVector
        self._db = lancedb.connect(str(self.path))
        if TABLE_NAME in self._db.list_tables():
            self._table = self._db.open_table(TABLE_NAME)
        else:
            self._table = self._db.create_table(TABLE_NAME, schema=LeadVector)

    def add(self, lead_id: str, text: str, vector: list[float]) -> None:
        """Upsert one lead's embedding (vector must be 384 floats)."""
        if len(vector) != EMBEDDING_DIM:
            raise ValueError(
                f"vector must be {EMBEDDING_DIM}-dim, got {len(vector)}"
            )
        self._table.merge_insert("lead_id").when_matched_update_all().when_not_matched_insert_all().execute(
            [{"lead_id": lead_id, "text": text, "vector": vector}]
        )

    def add_many(self, rows: list[dict]) -> None:
        """Upsert several leads; each row is lead_id/text/vector."""
        for row in rows:
            if len(row["vector"]) != EMBEDDING_DIM:
                raise ValueError(
                    f"vector must be {EMBEDDING_DIM}-dim, got {len(row['vector'])}"
                )
        self._table.merge_insert("lead_id").when_matched_update_all().when_not_matched_insert_all().execute(
            [{"lead_id": r["lead_id"], "text": r["text"], "vector": r["vector"]}
             for r in rows]
        )

    def search(self, vector: list[float], limit: int = 10) -> list[dict]:
        """Nearest leads to ``vector`` (cosine distance), closest first.

        Returns ``[{"lead_id", "text", "_distance"}]`` — ``_distance``
        is the LanceDB distance (lower is closer; cosine distance is
        ``1 - cosine_similarity`` for normalised vectors).
        """
        if len(vector) != EMBEDDING_DIM:
            raise ValueError(
                f"vector must be {EMBEDDING_DIM}-dim, got {len(vector)}"
            )
        return (
            self._table.search(vector, vector_column_name="vector")
            .limit(limit)
            .to_list()
        )

    def count(self) -> int:
        """Number of leads stored."""
        return self._table.count_rows()

    def get(self, lead_id: str) -> dict | None:
        """The stored row for one lead, or None when it is not stored."""
        rows = self._table.search().where(
            f"lead_id = {_sql_literal(lead_id)}").limit(1).to_list()
        return rows[0] if rows else None
