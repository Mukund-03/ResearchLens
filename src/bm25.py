"""Revision-local BM25 with conservative, versioned technical tokenization."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import heapq
import math
import re
import unicodedata
from collections.abc import Callable, Iterable

TOKENIZER_VERSION = "technical_nfkc_casefold_v1"
_DASHES = str.maketrans({c: "-" for c in "‐‑‒–—−"})
_TOKEN = re.compile(r"[^\W_]+(?:[_-][^\W_]+)*(?:\+\+|#)?", re.UNICODE)


def tokenize(text: str) -> list[str]:
    """Keep whole technical identifiers; no stemming or stop-word removal."""
    if not isinstance(text, str):
        raise ValueError("BM25 input must be text")
    normalized = unicodedata.normalize("NFKC", text).casefold().translate(_DASHES)
    return _TOKEN.findall(normalized)


class BM25OperationalError(RuntimeError):
    """Only explicitly recoverable sparse-operation categories permit fallback."""
    def __init__(self, category: str = "index_unavailable") -> None:
        if category not in ("index_unavailable", "resource_unavailable"):
            raise ValueError("Invalid BM25 failure category")
        self.category = category
        super().__init__("Sparse retrieval temporarily unavailable")


@dataclass(frozen=True)
class BM25Hit:
    position: int
    score: float


class BM25Index:
    def __init__(self, texts: Iterable[str], k1: float = 1.2, b: float = .75,
                 check_deadline: Callable[[], object] | None = None) -> None:
        if type(k1) not in (int, float) or not math.isfinite(k1) or k1 <= 0:
            raise ValueError("Invalid BM25 k1")
        if type(b) not in (int, float) or not math.isfinite(b) or not 0 <= b <= 1:
            raise ValueError("Invalid BM25 b")
        self.k1, self.b = k1, b
        self.postings: dict[str, dict[int, int]] = {}
        self.lengths: list[int] = []
        self.check_deadline = check_deadline or (lambda: None)
        for position, text in enumerate(texts):
            self.check_deadline()
            counts = Counter(tokenize(text))
            self.lengths.append(sum(counts.values()))
            for term, frequency in counts.items():
                self.postings.setdefault(term, {})[position] = frequency
        self.document_count = len(self.lengths)
        self.avgdl = sum(self.lengths) / self.document_count if self.document_count else 0.0
        self.check_deadline()

    def document_frequency(self, term: str) -> int:
        return len(self.postings.get(term, {}))

    def idf(self, term: str) -> float:
        df = self.document_frequency(term)
        return math.log1p((self.document_count - df + .5) / (df + .5)) if self.document_count else 0.0

    def scores(self, query: str) -> dict[int, float]:
        self.check_deadline()
        scores: dict[int, float] = {}
        if not self.avgdl:
            return scores
        # Classic BM25 without an extra query-TF factor: each distinct term contributes once.
        for term in dict.fromkeys(tokenize(query)):
            idf = self.idf(term)
            for iteration, (position, frequency) in enumerate(self.postings.get(term, {}).items()):
                if iteration % 64 == 0:
                    self.check_deadline()
                denominator = frequency + self.k1 * (1 - self.b + self.b * self.lengths[position] / self.avgdl)
                scores[position] = scores.get(position, 0.0) + idf * frequency * (self.k1 + 1) / denominator
        self.check_deadline()
        return scores

    @staticmethod
    def ranked(scores: dict[int, float], limit: int = 40) -> list[BM25Hit]:
        if type(limit) is not int or limit < 0:
            raise ValueError("Invalid BM25 candidate limit")
        if any(not math.isfinite(score) or score <= 0 for score in scores.values()):
            raise ValueError("Invalid BM25 score")
        positions = heapq.nsmallest(limit, scores, key=lambda p: (-scores[p], p))
        return [BM25Hit(position, scores[position]) for position in positions]

    def search(self, query: str, limit: int = 40) -> list[BM25Hit]:
        return self.ranked(self.scores(query), limit)
