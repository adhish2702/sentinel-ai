"""Sentence embeddings (a BERT-family model) and the cross-encoder used for reranking.

Both run on the CPU by default: queries are short, and the GPU is shared with training and video jobs.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Sequence
from functools import lru_cache
from typing import Any, Protocol

import numpy as np

from shared.config import get_settings

log = logging.getLogger("sentinel.nlp.embeddings")

RERANK_MODEL = "cross-encoder/ms-marco-MiniLM-L6-v2"
_load_lock = threading.Lock()


class Embedder(Protocol):
    name: str

    def encode(self, texts: Sequence[str], *, progress: bool = False) -> np.ndarray:
        """Unit-length float32 vectors, one row per text."""


def _load(factory: Any, name: str, device: str) -> Any:
    """Prefer the local cache: contacting the model hub on every start is slow and fails offline."""
    try:
        return factory(name, device=device, local_files_only=True)
    except (OSError, ValueError):
        log.info("Downloading %s", name)
        return factory(name, device=device)


class SentenceEmbedder:
    def __init__(self, name: str | None = None, device: str = "cpu") -> None:
        self.name = name or get_settings().embedding_model
        self.device = device
        self._model: Any = None

    def encode(self, texts: Sequence[str], *, progress: bool = False) -> np.ndarray:
        with _load_lock:
            if self._model is None:
                from sentence_transformers import SentenceTransformer

                self._model = _load(SentenceTransformer, self.name, self.device)
        vectors = self._model.encode(
            list(texts), batch_size=64, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=progress,
        )
        return np.asarray(vectors, dtype=np.float32)


class Reranker:
    def __init__(self, name: str = RERANK_MODEL, device: str = "cpu") -> None:
        self.name, self.device = name, device
        self._model: Any = None

    def score(self, query: str, passages: Sequence[str]) -> np.ndarray:
        with _load_lock:
            if self._model is None:
                from sentence_transformers import CrossEncoder

                self._model = _load(CrossEncoder, self.name, self.device)
        return np.asarray(self._model.predict([(query, p) for p in passages], show_progress_bar=False), dtype=float)


@lru_cache
def default_embedder() -> Embedder:
    return SentenceEmbedder()


@lru_cache
def default_reranker() -> Reranker:
    return Reranker()
