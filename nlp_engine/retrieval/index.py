"""Persistent hybrid index: FAISS for meaning, BM25 for exact words, fused by reciprocal rank.

``python -m nlp_engine.retrieval.index`` builds or refreshes it. Only documents whose text changed are
embedded again. Every build is written to its own folder and activated by replacing one small pointer
file, so a running API never reads a half-written index.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import logging
import os
import shutil
import threading
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np

from nlp_engine.embeddings import Embedder, SentenceEmbedder, default_embedder, default_reranker
from nlp_engine.retrieval.bm25 import BM25
from nlp_engine.retrieval.documents import Document, build_documents
from shared.config import get_settings
from shared.registry import data_version

log = logging.getLogger("sentinel.nlp.index")

Mode = Literal["hybrid", "dense", "lexical"]
CANDIDATES = 50  # taken from each ranking before fusion
RRF_K = 20
# On the 42 questions of nlp_engine.retrieval.evaluate the cross-encoder raises recall@1 from 0.74 to 0.95 and
# MRR from 0.85 to 0.96; recall@5 drops by one question. Depths 8, 12 and 20 score the same, so the cheapest is used.
RERANK_BY_DEFAULT = True
RERANK_DEPTH = 8


class IndexNotBuilt(RuntimeError):
    """There is no document index yet."""


@dataclass
class _Loaded:
    build: str
    documents: list[Document]
    faiss: Any
    bm25: BM25
    vectors: np.ndarray
    info: dict[str, Any]


_loaded: _Loaded | None = None
_lock = threading.Lock()


def index_dir() -> Path:
    return get_settings().runtime_dir / "nlp" / "index"


def _pointer(root: Path) -> dict[str, Any] | None:
    path = root / "current.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _hash(document: Document) -> str:
    # Links and metadata are not embedded, so a changed id alone does not cost an embedding.
    return hashlib.sha256(f"{document.title}\n{document.text}".encode()).hexdigest()[:24]


def build_index(documents: Sequence[Document] | None = None, embedder: Embedder | None = None,
                root: Path | None = None, progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Create or refresh the index and return ``index_status()`` plus how many documents were embedded."""
    import faiss

    started, say = time.perf_counter(), progress or log.info
    root, embedder = root or index_dir(), embedder or default_embedder()
    documents = list(documents) if documents is not None else build_documents()
    if not documents:
        raise ValueError("There are no documents to index. Load the database first.")
    hashes = [_hash(d) for d in documents]
    known = _previous_vectors(root, embedder.name)
    missing = [i for i, h in enumerate(hashes) if h not in known]
    say(f"{len(documents)} documents, {len(missing)} to embed with {embedder.name}")
    if missing:
        fresh = embedder.encode([f"{documents[i].title}. {documents[i].text}" for i in missing],
                                progress=progress is not None)
        known.update({hashes[i]: vector for i, vector in zip(missing, fresh, strict=True)})
    vectors = np.stack([known[h] for h in hashes]).astype(np.float32)
    dense = faiss.IndexFlatIP(vectors.shape[1])  # exact search: a few thousand vectors take under a millisecond
    dense.add(vectors)

    build = f"{dt.datetime.now(dt.UTC):%Y%m%d-%H%M%S-%f}"
    folder = root / build
    folder.mkdir(parents=True)
    # FAISS cannot open non-ASCII Windows paths itself, so the bytes are written from Python.
    (folder / "dense.faiss").write_bytes(faiss.serialize_index(dense).tobytes())
    np.save(folder / "vectors.npy", vectors)
    (folder / "documents.json").write_text(
        json.dumps([{**asdict(d), "hash": h} for d, h in zip(documents, hashes, strict=True)], ensure_ascii=False),
        encoding="utf-8")
    info = {
        "build": build, "embedding_model": embedder.name, "dimension": int(vectors.shape[1]),
        "documents": len(documents), "by_kind": dict(Counter(d.kind for d in documents)),
        "built_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "data_version": data_version(),
    }
    pointer = root / "current.json.tmp"
    pointer.write_text(json.dumps(info), encoding="utf-8")
    os.replace(pointer, root / "current.json")
    for old in root.iterdir():
        if old.is_dir() and old.name != build:
            shutil.rmtree(old, ignore_errors=True)
    seconds = round(time.perf_counter() - started, 1)
    say(f"Index ready in {seconds} s")
    return {**info, "embedded": len(missing), "seconds": seconds}


def _previous_vectors(root: Path, model: str) -> dict[str, np.ndarray]:
    info = _pointer(root)
    if not info or info["embedding_model"] != model:
        return {}
    folder = root / info["build"]
    try:
        documents = json.loads((folder / "documents.json").read_text(encoding="utf-8"))
        vectors = np.load(folder / "vectors.npy")
    except (OSError, ValueError):
        log.warning("The previous index is unreadable; every document is embedded again")
        return {}
    return {d["hash"]: v for d, v in zip(documents, vectors, strict=True)}


def index_status(root: Path | None = None) -> dict[str, Any]:
    """Never raises: the status page also needs an answer when nothing was built."""
    info = _pointer(root or index_dir())
    if info is None:
        return {"built": False, "documents": 0, "by_kind": {}, "built_at": None, "stale": False,
                "embedding_model": get_settings().embedding_model, "data_version": None}
    # After new data was ingested, ids behind the links may have changed.
    return {"built": True, "stale": info["data_version"] != data_version(), **info}


def _load(root: Path) -> _Loaded:
    global _loaded
    import faiss

    info = _pointer(root)
    if info is None:
        raise IndexNotBuilt("The document index has not been built. Run: python -m nlp_engine.retrieval.index")
    with _lock:
        if _loaded is None or _loaded.build != info["build"]:
            folder = root / info["build"]
            raw = json.loads((folder / "documents.json").read_text(encoding="utf-8"))
            documents = [Document(**{k: v for k, v in d.items() if k != "hash"}) for d in raw]
            dense = faiss.deserialize_index(np.frombuffer((folder / "dense.faiss").read_bytes(), dtype=np.uint8))
            _loaded = _Loaded(info["build"], documents, dense, BM25([f"{d.title} {d.title} {d.text}" for d in documents]),
                              np.load(folder / "vectors.npy"), info)
        return _loaded


def search(query: str, k: int = 5, *, kinds: Sequence[str] | None = None, mode: Mode = "hybrid",
           rerank: bool | None = None, embedder: Embedder | None = None, root: Path | None = None) -> list[dict[str, Any]]:
    """Best passages for a question: ``{id, kind, title, text, link, score, relevance}``.

    ``score`` is cosine similarity. ``relevance`` is the cross-encoder's logit, or None without reranking:
    above zero the passage probably answers the question.
    """
    index = _load(root or index_dir())
    allowed = None
    if kinds:
        allowed = np.array([d.kind in kinds for d in index.documents])
    rankings, cosine = [], None
    if mode != "lexical":
        vector = (embedder or default_embedder()).encode([query])
        if vector.shape[1] != index.info["dimension"]:
            raise IndexNotBuilt("The embedding model changed. Rebuild with: python -m nlp_engine.retrieval.index")
        depth = len(index.documents) if allowed is not None else CANDIDATES
        _, ids = index.faiss.search(vector, min(depth, len(index.documents)))
        cosine = index.vectors @ vector[0]
        rankings.append([int(i) for i in ids[0] if allowed is None or allowed[i]][:CANDIDATES])
    if mode != "dense":
        lexical = index.bm25.scores(query)
        if allowed is not None:
            lexical = np.where(allowed, lexical, 0)
        order = np.argsort(-lexical, kind="stable")[:CANDIDATES]
        rankings.append([int(i) for i in order if lexical[i] > 0])
    fused: dict[int, float] = {}
    for ranking in rankings:
        for position, i in enumerate(ranking):
            fused[i] = fused.get(i, 0.0) + 1 / (RRF_K + position + 1)
    best = sorted(fused, key=lambda i: -fused[i])
    relevance: dict[int, float] = {}
    if best and (RERANK_BY_DEFAULT if rerank is None else rerank):
        head = best[:max(RERANK_DEPTH, k)]
        judged = default_reranker().score(query, [f"{index.documents[i].title}. {index.documents[i].text}" for i in head])
        relevance = {i: round(float(x), 2) for i, x in zip(head, judged, strict=True)}
        best = [head[j] for j in np.argsort(-judged, kind="stable")]
    return [{
        "id": index.documents[i].id, "kind": index.documents[i].kind, "title": index.documents[i].title,
        "text": index.documents[i].text, "link": index.documents[i].link,
        "score": round(float(cosine[i]), 3) if cosine is not None else round(float(fused[i]), 4),
        "relevance": relevance.get(i),
    } for i in best[:k]]


def main() -> None:
    parser = argparse.ArgumentParser(description="Build or refresh the document index of the football analyst.")
    parser.add_argument("--device", default="cpu", help="cpu (default) or cuda, if the GPU is free")
    parser.add_argument("--threads", type=int, default=4, help="CPU threads used for embedding")
    parser.add_argument("--status", action="store_true", help="show the current index and exit")
    args = parser.parse_args()
    if args.status:
        print(json.dumps(index_status(), indent=2))
        return
    import torch

    torch.set_num_threads(args.threads)
    print(json.dumps(build_index(embedder=SentenceEmbedder(device=args.device), progress=print), indent=2))


if __name__ == "__main__":
    main()
