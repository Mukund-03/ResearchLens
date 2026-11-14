"""One request-local sparse index, existing dense scoring, and bounded rank fusion."""
from __future__ import annotations

from dataclasses import dataclass, replace
import logging
import math
import time
from typing import Any

from src.bm25 import BM25Index, BM25OperationalError, TOKENIZER_VERSION
from src.embeddings import EmbeddingService
from src.evidence import MAX_QUESTION_CHARS, diverse_passages
from src.models import RetrievedPassage, RetrievalResult, TextChunk
from src.observability import safe_event
from src.provider_policy import operation_budget
from src.retrieval import RankingConfig, Retriever, SemanticRetriever
from src.validation import validate_chunks

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class HybridConfig:
    k1: float = 1.2
    b: float = .75
    rrf_k: int = 20
    dense_candidates: int = 40
    bm25_candidates: int = 40
    max_chunks: int = 5000
    operation_timeout: float = 90.0

    def __post_init__(self) -> None:
        if type(self.rrf_k) is not int or self.rrf_k <= 0:
            raise ValueError("Invalid RRF constant")
        if any(type(n) is not int or not 1 <= n <= 40 for n in (self.dense_candidates, self.bm25_candidates)):
            raise ValueError("Invalid hybrid candidate count")
        if type(self.max_chunks) is not int or not 1 <= self.max_chunks <= 5000:
            raise ValueError("Invalid hybrid corpus limit")
        if not math.isfinite(self.operation_timeout) or self.operation_timeout <= 0:
            raise ValueError("Invalid retrieval timeout")
        if not math.isfinite(self.k1) or self.k1 <= 0 or not math.isfinite(self.b) or not 0 <= self.b <= 1:
            raise ValueError("Invalid BM25 parameters")


def reciprocal_rank_fusion(dense: list[RetrievedPassage], sparse: list[RetrievedPassage],
                          revision_id: str, k: int = 20) -> list[RetrievedPassage]:
    """Return the <=80 candidate union; exact-content deduplication follows fusion."""
    if not isinstance(revision_id, str) or not revision_id.strip() or type(k) is not int or k <= 0:
        raise ValueError("Invalid fusion configuration")
    if len(dense) > 40 or len(sparse) > 40:
        raise ValueError("Fusion candidate limit exceeded")
    candidates: dict[tuple[str, str], RetrievedPassage] = {}
    scores: dict[tuple[str, str], float] = {}
    document_id: str | None = None
    for branch in (dense, sparse):
        seen: set[tuple[str, str]] = set()
        rank = 0
        for passage in branch:
            if (passage.revision_id != revision_id or not isinstance(passage.chunk_id, str)
                    or not passage.chunk_id.strip() or not isinstance(passage.document_id, str)
                    or not passage.document_id.strip()):
                raise ValueError("Fusion candidate identity mismatch")
            if not isinstance(passage.text, str) or not passage.text.strip() or not isinstance(passage.metadata, dict):
                raise ValueError("Invalid fusion candidate content")
            document_id = document_id or passage.document_id
            if passage.document_id != document_id:
                raise ValueError("Fusion crosses document binding")
            if type(passage.raw_similarity) not in (float, int) or not math.isfinite(passage.raw_similarity) or not -1.000001 <= passage.raw_similarity <= 1.000001:
                raise ValueError("Invalid candidate cosine")
            for value in (passage.bm25_score, passage.dense_ranking_score):
                if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
                    raise ValueError("Invalid candidate ranking score")
            if passage.bm25_score is not None and passage.bm25_score < 0:
                raise ValueError("Invalid sparse candidate score")
            key = (revision_id, passage.chunk_id)
            previous = candidates.get(key)
            if previous is not None and (
                previous.text != passage.text or previous.page_no != passage.page_no
                or previous.page_numbers != passage.page_numbers or previous.section_heading != passage.section_heading
                or previous.metadata != passage.metadata or previous.raw_similarity != passage.raw_similarity
            ):
                raise ValueError("Conflicting fusion candidate content")
            if key in seen:
                continue
            seen.add(key)
            rank += 1
            candidates.setdefault(key, passage)
            scores[key] = scores.get(key, 0.0) + 1 / (k + rank)
    ordered = sorted(scores, key=lambda identity: (-scores[identity], identity))
    return [replace(candidates[key], similarity_score=scores[key], ranking_score=scores[key],
                    rrf_score=scores[key]) for key in ordered]


def combine_diagnostics(results: list[RetrievalResult], final_count: int) -> dict[str, Any]:
    if not results:
        return {}
    parts = [r.diagnostics for r in results]
    degraded = [p for p in parts if p["degraded"]]
    result = dict(parts[0])
    result.update(mode="dense_fallback" if degraded else "hybrid", degraded=bool(degraded),
                  failure_category=degraded[0]["failure_category"] if degraded else None,
                  final_candidate_count=final_count)
    if len(parts) > 1:
        # Build happened once for this batch; scoring/ranking/fusion are per-part.
        for key in ("dense_candidate_count", "bm25_candidate_count", "fused_candidate_count",
                    "bm25_scoring_ms", "dense_ranking_ms", "fusion_ms"):
            result[key] = sum(p[key] for p in parts)
        result["parts"] = [{"part_id": i, **part} for i, part in enumerate(parts, 1)]
    return result


class HybridRetriever(Retriever):
    def __init__(self, embedding_service: EmbeddingService, *, revision_id: str | None = None,
                 config: HybridConfig | None = None) -> None:
        self.embedding_service = embedding_service
        self.dense = SemanticRetriever(embedding_service)
        self.config = config or HybridConfig()
        # Offline adapters have no PostgreSQL revision. This scope never survives a request.
        self.revision_id = revision_id or "request-local"

    def _validate(self, queries: list[str], chunks: list[TextChunk], vectors: list[list[float]], top_k: int) -> None:
        if type(top_k) is not int or not 1 <= top_k <= 20:
            raise ValueError("Retrieval count must be between 1 and 20")
        if any(not isinstance(q, str) or not q.strip() or len(q) > MAX_QUESTION_CHARS for q in queries):
            raise ValueError("Invalid retrieval query")
        if len(chunks) > self.config.max_chunks:
            raise ValueError("Retrieval corpus limit exceeded")
        if chunks:
            validate_chunks(chunks)
        if len(chunks) != len(vectors):
            raise ValueError("Chunk/vector mapping mismatch")

    def rank_queries(self, queries: list[str], query_vectors: list[list[float]],
                     chunks: list[TextChunk], vectors: list[list[float]], top_k: int = 5,
                     source_identifier: str = "", ranking_config: RankingConfig | None = None,
                     *, revision_id: str | None = None) -> list[RetrievalResult]:
        """Shared scoring entry point for validated revisions and actual query embeddings."""
        cfg = self.config
        with operation_budget(cfg.operation_timeout) as budget:
            self._validate(queries, chunks, vectors, top_k)
            scope = revision_id or self.revision_id
            if not isinstance(scope, str) or not scope.strip():
                raise ValueError("Missing retrieval revision")
            if not queries:
                return []
            diagnostics = {"mode": "hybrid", "tokenizer_version": TOKENIZER_VERSION,
                "bm25_k1": cfg.k1, "bm25_b": cfg.b, "rrf_k": cfg.rrf_k,
                "dense_candidate_count": 0, "bm25_candidate_count": 0, "fused_candidate_count": 0,
                "final_candidate_count": 0, "bm25_build_ms": 0.0, "bm25_scoring_ms": 0.0,
                "dense_ranking_ms": 0.0, "fusion_ms": 0.0, "degraded": False, "failure_category": None}
            if not chunks:
                return [RetrievalResult([], dict(diagnostics)) for _ in queries]
            start = time.perf_counter()
            # Same NumPy cosine, vector validation and section adjustments as dense batch retrieval.
            full_dense = self.dense.rank_vectors(queries, query_vectors, chunks, vectors,
                top_k=len(chunks), source_identifier=source_identifier,
                ranking_config=ranking_config, deduplicate=False)
            if len(full_dense) != len(queries) or any(len(r) != len(chunks) for r in full_dense):
                raise ValueError("Dense scoring did not cover the validated corpus")
            dense_ms = (time.perf_counter() - start) * 1000 / len(queries)
            budget.remaining()
            index: BM25Index | None = None
            failure: str | None = None
            start = time.perf_counter()
            try:
                index = BM25Index((c.text for c in chunks), cfg.k1, cfg.b, budget.remaining)
            except BM25OperationalError as error:
                failure = error.category
            except MemoryError:
                failure = "resource_unavailable"
            build_ms = (time.perf_counter() - start) * 1000
            budget.remaining()
            results = []
            positions = {chunk.chunk_id: position for position, chunk in enumerate(chunks)}
            for query, dense_all in zip(queries, full_dense):
                budget.remaining()
                detail = dict(diagnostics, dense_ranking_ms=dense_ms, bm25_build_ms=build_ms)
                dense_candidates = diverse_passages(dense_all, cfg.dense_candidates)
                detail["dense_candidate_count"] = len(dense_candidates)
                scoring_failure = failure
                scores: dict[int, float] = {}
                hits = []
                start = time.perf_counter()
                if index is not None:
                    try:
                        scores = index.scores(query)
                        hits = index.ranked(scores, cfg.bm25_candidates)
                    except BM25OperationalError as error:
                        scoring_failure = error.category
                    except MemoryError:
                        scoring_failure = "resource_unavailable"
                detail["bm25_scoring_ms"] = (time.perf_counter() - start) * 1000
                budget.remaining()
                if scoring_failure:
                    failure = scoring_failure
                    index = None
                    detail.update(mode="dense_fallback", degraded=True, failure_category=scoring_failure,
                                  final_candidate_count=min(top_k, len(dense_candidates)))
                    safe_event(logger, "retrieval_degraded", outcome="dense_fallback", code=scoring_failure)
                    fallback = [replace(p, revision_id=scope, dense_ranking_score=p.ranking_score)
                                for p in diverse_passages(dense_all, top_k)]
                    results.append(RetrievalResult(fallback, detail))
                    continue
                # Reference the full dense scores, but decorate only the bounded candidate union.
                by_id = {p.chunk_id: p for p in dense_all}
                by_id.update((p.chunk_id, p) for p in dense_candidates)
                candidate_ids = {p.chunk_id for p in dense_candidates} | {chunks[h.position].chunk_id for h in hits}
                by_id = {key: replace(by_id[key], revision_id=scope, dense_ranking_score=by_id[key].ranking_score,
                                     bm25_score=scores.get(positions[key], 0.0)) for key in candidate_ids}
                dense_candidates = [by_id[p.chunk_id] for p in dense_candidates]
                sparse_candidates = [by_id[chunks[h.position].chunk_id] for h in hits]
                detail["bm25_candidate_count"] = len(sparse_candidates)
                start = time.perf_counter()
                fused = reciprocal_rank_fusion(dense_candidates, sparse_candidates, scope, cfg.rrf_k)
                detail["fused_candidate_count"] = len(fused)
                passages = diverse_passages(fused, top_k)
                detail["fusion_ms"] = (time.perf_counter() - start) * 1000
                detail["final_candidate_count"] = len(passages)
                budget.remaining()
                results.append(RetrievalResult(passages, detail))
            if failure:
                # A multipart response advertises one mode. Do not mix prior hybrid
                # parts with later dense fallback while claiming semantic-only results.
                for result, dense_all in zip(results, full_dense):
                    result.passages = [replace(p, revision_id=scope, dense_ranking_score=p.ranking_score)
                                       for p in diverse_passages(dense_all, top_k)]
                    result.diagnostics.update(mode="dense_fallback", degraded=True, failure_category=failure,
                                              final_candidate_count=len(result.passages))
            budget.remaining()
            return results

    def retrieve_with_diagnostics(self, query: str, chunks: list[TextChunk], vectors: list[list[float]],
                                  top_k: int = 5, source_identifier: str = "",
                                  ranking_config: RankingConfig | None = None) -> RetrievalResult:
        if not (query or "").strip():
            return RetrievalResult([], {})
        with operation_budget(self.config.operation_timeout):
            self._validate([query], chunks, vectors, top_k)
            if not chunks:
                return self.rank_queries([query], [], chunks, vectors, top_k)[0]
            query_vector = self.embedding_service.embed_query(query.strip())
            return self.rank_queries([query], [query_vector], chunks, vectors, top_k,
                                     source_identifier, ranking_config)[0]

    def retrieve_batch_with_diagnostics(self, queries: list[str], chunks: list[TextChunk],
                                       vectors: list[list[float]], top_k: int = 5,
                                       source_identifier: str = "", ranking_config: RankingConfig | None = None) -> list[RetrievalResult]:
        with operation_budget(self.config.operation_timeout):
            self._validate(queries, chunks, vectors, top_k)
            query_vectors = self.embedding_service.embed_queries(queries) if queries and chunks else []
            return self.rank_queries(queries, query_vectors, chunks, vectors, top_k,
                                     source_identifier, ranking_config)

    def retrieve(self, query: str, chunks: list[TextChunk], vectors: list[list[float]],
                 top_k: int = 5, source_identifier: str = "",
                 ranking_config: RankingConfig | None = None) -> list[RetrievedPassage]:
        return self.retrieve_with_diagnostics(query, chunks, vectors, top_k, source_identifier, ranking_config).passages

    def retrieve_batch(self, queries: list[str], chunks: list[TextChunk], vectors: list[list[float]],
                       top_k: int = 5, source_identifier: str = "",
                       ranking_config: RankingConfig | None = None) -> list[list[RetrievedPassage]]:
        return [r.passages for r in self.retrieve_batch_with_diagnostics(queries, chunks, vectors, top_k,
                                                                      source_identifier, ranking_config)]
