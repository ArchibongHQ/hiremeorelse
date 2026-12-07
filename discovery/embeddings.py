# Copyright (c) 2026 Peter Archibong (ArchibongHQ)
# HireMeOrElse — Phase 1 Discovery. AGPL-3.0.
"""Real local embeddings — ONNX all-MiniLM-L6-v2 (PRD §6; Plan §6, R3).

This is the real semantic backend for :mod:`discovery.ranking`, not
the hash fallback. It runs the ``sentence-transformers/all-MiniLM-L6-v2``
model locally through ``onnxruntime`` (no API key, no network at
inference time) and produces genuine 384-dim mean-pooled, L2-normalised
vectors. The tokenizer comes from ``transformers`` (``tokenizers`` only
— no PyTorch needed).

Model files live under ``~/.hiremeorelse/models/all-MiniLM-L6-v2/``
(or ``$HIREMEORELSE_MODEL_DIR``) and are downloaded once from
Hugging Face on first use — only the ONNX weights plus the tokenizer
files (``onnx/model.onnx``, ``tokenizer.json``, ``tokenizer_config.json``,
``vocab.txt``, ``config.json``). If the dependencies or the model are
missing, :func:`load_embedder` raises a ``RuntimeError`` that says so
plainly; callers fall back to the labelled hash fallback in
:mod:`discovery.ranking` (``semantic_backend="hash-fallback"``) and
never to a faked embedding.

Heavy imports (``onnxruntime``, ``transformers``) happen lazily inside
:func:`load_embedder` so importing this module never pulls them in.
"""

from __future__ import annotations

import os
from pathlib import Path

from discovery.ranking import EMBEDDING_DIM

MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_DIR_NAME = "all-MiniLM-L6-v2"
MAX_SEQ_LEN = 256  # MiniLM's max sequence length (word pieces)

# Only the files the ONNX path needs — no PyTorch weights (pytorch_model.bin
# is ~90 MB we would never load).
_MODEL_FILES = (
    "onnx/model.onnx",
    "tokenizer.json",
    "tokenizer_config.json",
    "vocab.txt",
    "config.json",
)

_embedder = None  # module-level cache; see reset_embedder()


def default_model_dir() -> Path:
    """Where the model files live (env override first)."""
    env = os.environ.get("HIREMEORELSE_MODEL_DIR")
    if env:
        return Path(env).expanduser()
    return Path("~/.hiremeorelse/models").expanduser() / MODEL_DIR_NAME


def embedding_available() -> tuple[bool, str]:
    """(True, "") when the deps + model files are present, else (False, why).

    Checked, not assumed: imports the optional deps and looks for the
    model files on disk. A download is never triggered by this check.
    """
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        return False, "onnxruntime is not installed (pip install hiremeorelse[vector])"
    try:
        import transformers  # noqa: F401
    except ImportError:
        return False, "transformers is not installed (pip install hiremeorelse[vector])"
    model_dir = default_model_dir()
    missing = [f for f in _MODEL_FILES if not (model_dir / f).exists()]
    if missing:
        return False, (
            f"model files missing under {model_dir}: {', '.join(missing)} "
            "(run download_model() once, or set HIREMEORELSE_MODEL_DIR)"
        )
    return True, ""


def download_model(model_dir: Path | str | None = None) -> Path:
    """Download the ONNX model + tokenizer files from Hugging Face once.

    Returns the model directory. Requires ``huggingface_hub`` (a
    dependency of ``transformers``) and network access; raises
    ``RuntimeError`` with the cause when it cannot download.
    """
    try:
        from huggingface_hub import snapshot_download
    except ImportError as exc:
        raise RuntimeError(
            "huggingface_hub is not installed "
            "(pip install hiremeorelse[vector])"
        ) from exc
    target = Path(model_dir).expanduser() if model_dir else default_model_dir()
    try:
        snapshot_download(
            repo_id=MODEL_ID,
            local_dir=str(target),
            allow_patterns=list(_MODEL_FILES),
        )
    except Exception as exc:  # noqa: BLE001 - wrapped with context
        raise RuntimeError(f"could not download {MODEL_ID}: {exc}") from exc
    return target


class OnnxEmbedder:
    """all-MiniLM-L6-v2 via ONNX Runtime: ``embed(text) -> list[float]``.

    Mean-pooled token embeddings weighted by the attention mask, then
    L2-normalised — the same pooling sentence-transformers uses, so the
    vectors are comparable to the published model. Output is always
    ``EMBEDDING_DIM`` (384) floats. Empty/whitespace text embeds to the
    zero vector (callers treat that as "no semantic signal", same as
    the hash fallback).
    """

    def __init__(self, model_dir: Path | str | None = None):
        try:
            import onnxruntime as ort
        except ImportError as exc:
            raise RuntimeError(
                "onnxruntime is not installed "
                "(pip install hiremeorelse[vector])"
            ) from exc
        try:
            from transformers import AutoTokenizer
        except ImportError as exc:
            raise RuntimeError(
                "transformers is not installed "
                "(pip install hiremeorelse[vector])"
            ) from exc
        self.model_dir = Path(model_dir).expanduser() if model_dir else default_model_dir()
        onnx_path = self.model_dir / "onnx" / "model.onnx"
        if not onnx_path.exists():
            raise RuntimeError(
                f"ONNX model not found at {onnx_path} "
                "(run download_model() once, or set HIREMEORELSE_MODEL_DIR)"
            )
        self.tokenizer = AutoTokenizer.from_pretrained(str(self.model_dir))
        self.session = ort.InferenceSession(
            str(onnx_path), providers=["CPUExecutionProvider"]
        )

    def embed(self, text: str) -> list[float]:
        """Embed one text; returns a 384-dim L2-normalised vector."""
        return self.embed_batch([text])[0]

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch; returns one 384-dim vector per input text."""
        import numpy as np

        encoded = self.tokenizer(
            list(texts),
            padding=True,
            truncation=True,
            max_length=MAX_SEQ_LEN,
            return_tensors="np",
        )
        outputs = self.session.run(
            None,
            {
                "input_ids": encoded["input_ids"],
                "attention_mask": encoded["attention_mask"],
                "token_type_ids": encoded.get(
                    "token_type_ids",
                    np.zeros_like(encoded["input_ids"]),
                ),
            },
        )
        token_embeddings = outputs[0]  # (batch, seq, 384)
        mask = encoded["attention_mask"][..., None].astype(float)
        summed = (token_embeddings * mask).sum(axis=1)
        counts = mask.sum(axis=1)
        counts = np.maximum(counts, 1e-9)
        mean_pooled = summed / counts
        norms = np.linalg.norm(mean_pooled, axis=1, keepdims=True)
        norms = np.maximum(norms, 1e-9)
        normalised = mean_pooled / norms
        result = []
        for i, text in enumerate(texts):
            if not str(text or "").strip():
                result.append([0.0] * EMBEDDING_DIM)
            else:
                result.append([float(v) for v in normalised[i]])
        return result

    def __call__(self, text: str) -> list[float]:
        """So an embedder can be passed straight as ``embed=`` to ranking."""
        return self.embed(text)


def load_embedder(model_dir: Path | str | None = None) -> OnnxEmbedder:
    """Load (and cache) the real ONNX embedder.

    Raises ``RuntimeError`` when the deps or the model files are
    missing — never returns a fake. Use :func:`embedding_available`
    first when a graceful fallback is wanted.
    """
    global _embedder
    if _embedder is not None and (
        model_dir is None
        or Path(model_dir).expanduser() == _embedder.model_dir
    ):
        return _embedder
    _embedder = OnnxEmbedder(model_dir)
    return _embedder


def reset_embedder() -> None:
    """Drop the cached embedder (tests only)."""
    global _embedder
    _embedder = None
