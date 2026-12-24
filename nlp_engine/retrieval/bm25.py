"""Okapi BM25 over an in-memory inverted index: exact names and rare words that embeddings blur."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Sequence

import numpy as np

from nlp_engine.text import tokens

K1, B = 1.4, 0.6
STOPWORDS = frozenset(
    "a an and are as at be by did do does for from had has have he her him his how i in is it its me my of on or our "
    "she so tell than that the their them they this to us was we were what when where which who why will with you "
    "your about".split()
)


class BM25:
    def __init__(self, texts: Sequence[str]) -> None:
        self.size = len(texts)
        lengths = np.zeros(self.size, dtype=np.float32)
        postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for i, text in enumerate(texts):
            counts = Counter(t for t in tokens(text) if t not in STOPWORDS)
            lengths[i] = sum(counts.values())
            for term, count in counts.items():
                postings[term].append((i, count))
        norm = K1 * (1 - B + B * lengths / max(float(lengths.mean()) if self.size else 1.0, 1.0))
        self._postings: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        for term, entries in postings.items():
            ids = np.fromiter((i for i, _ in entries), dtype=np.int32, count=len(entries))
            tf = np.fromiter((c for _, c in entries), dtype=np.float32, count=len(entries))
            idf = math.log(1 + (self.size - len(entries) + 0.5) / (len(entries) + 0.5))
            self._postings[term] = ids, idf * tf * (K1 + 1) / (tf + norm[ids])

    def scores(self, query: str) -> np.ndarray:
        out = np.zeros(self.size, dtype=np.float32)
        for term in set(tokens(query)) - STOPWORDS:
            if term in self._postings:
                ids, weights = self._postings[term]
                out[ids] += weights
        return out
