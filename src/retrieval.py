"""Semantic retrieval service for scientific evidence ranking.

Computes cosine similarity between query embeddings and document chunk embeddings,
returning ranked passages with page numbers, section headers, and exact text.
"""

from dataclasses import dataclass
from enum import Enum
import logging
import re
from abc import ABC, abstractmethod
from typing import Any, Callable, Optional

import numpy as np

from src.chunker import DocumentChunker, LayoutAwareChunker
from src.embeddings import EmbeddingService
from src.models import ChunkingConfig, ParsedDocument, RetrievedPassage, RetrievalResult, TextChunk
from src.validation import validate_chunks, validate_vectors
from src.storage import LocalVectorStore, VectorStore
from src.evidence import diverse_passages, plan_evidence, question_parts, EvidencePlan

logger = logging.getLogger(__name__)


class SectionType(str, Enum):
    """Canonical section categories for academic papers."""

    ABSTRACT = "abstract"
    INTRODUCTION = "introduction"
    METHODOLOGY = "methodology"
    RESULTS = "results"
    CONCLUSION = "conclusion"
    LIMITATIONS = "limitations"
    REFERENCES = "references"
    OTHER = "other"


class QueryIntent(str, Enum):
    """Classified user query intentions."""

    OVERVIEW = "overview"
    METHODOLOGY = "methodology"
    RESULTS = "results"
    LIMITATIONS = "limitations"
    CITATION = "citation"
    GENERAL = "general"


@dataclass
class RankingConfig:
    """Configurable scoring adjustments for section-aware retrieval ranking.

    Adjustments are bounded so semantic relevance from cosine similarity remains dominant.
    """

    enabled: bool = True
    reference_penalty: float = 0.05
    reference_citation_boost: float = 0.04
    abstract_boost: float = 0.03
    intro_boost: float = 0.015
    conclusion_boost: float = 0.01
    methodology_boost: float = 0.03
    results_boost: float = 0.03
    limitations_boost: float = 0.03


def classify_section_type(
    heading: Optional[str],
    text: Optional[str] = None,
) -> SectionType:
    """Classify a chunk into a canonical SectionType using heading and text heuristics."""
    h = (heading or "").strip().lower()
    t = (text or "").strip().lower()[:150]

    # 1. References / Bibliography
    if re.search(r"\b(references?|bibliography|works cited|literature cited)\b", h):
        return SectionType.REFERENCES
    if not h or h == "other":
        if t.startswith("references") or t.startswith("bibliography"):
            return SectionType.REFERENCES
        if re.match(r"^\[\d+\]\s+[a-z]", t):
            return SectionType.REFERENCES

    # 2. Abstract
    if re.search(r"\babstract\b", h):
        return SectionType.ABSTRACT
    # In many papers (e.g. IEEE), Abstract is formatted inline or under title
    if (
        t.startswith("abstract")
        or t.startswith("abstract —")
        or t.startswith("abstract -")
        or t.startswith("abstract:")
    ):
        return SectionType.ABSTRACT

    # 3. Limitations / Future Work
    if re.search(r"\b(limitation[s]?|future work|open issues?|threats to validity)\b", h):
        return SectionType.LIMITATIONS

    # 4. Conclusion
    if re.search(r"\b(conclusion[s]?|concluding remarks?|summary)\b", h):
        return SectionType.CONCLUSION

    # 5. Results & Experiments
    if re.search(
        r"\b(result[s]?|experiment[s]?|evaluation|benchmark[s]?|findings?|empirical analysis|performance analysis)\b",
        h,
    ):
        return SectionType.RESULTS

    # 6. Methodology & System Design
    if re.search(
        r"\b(method[s]?|methodology|proposed (system|scheme|model|approach|framework|architecture)|"
        r"modelling system|system model|architecture|implementation|algorithm[s]?|design)\b",
        h,
    ):
        return SectionType.METHODOLOGY

    # 7. Introduction & Background
    if re.search(r"\b(introduction|background|motivation|overview of)\b", h):
        return SectionType.INTRODUCTION

    return SectionType.OTHER


def classify_query_intent(query: str) -> QueryIntent:
    """Classify user query intent into canonical QueryIntent using pattern heuristics."""
    q = (query or "").strip().lower()
    if not q:
        return QueryIntent.GENERAL

    # 1. Citations / References
    if re.search(
        r"\b(who (wrote|authored)|cite[ds]?|citation[s]?|references?|prior (work|literature|studies)|bibliography|paper cited)\b",
        q,
    ):
        return QueryIntent.CITATION

    # 2. Limitations / Future Work / Challenges (check before methodology because queries often mention 'limitations of this approach/model')
    if re.search(
        r"\b(limitation[s]?|drawback[s]?|weakness(es)?|future work|open challenge[s]?|threats to validity)\b",
        q,
    ):
        return QueryIntent.LIMITATIONS

    # 3. Results / Findings / Evaluation
    if re.search(
        r"\b(result[s]?|performance|evaluation|experiment[s]?|benchmark[s]?|throughput|latency|accuracy|findings?)\b",
        q,
    ):
        return QueryIntent.RESULTS

    # 4. Broad Overview / Summary
    if re.search(
        r"\b(what is (this|the) (research )?paper about|what does (this|the) paper (do|propose|present)|"
        r"summary|summarize|overview|main contribution[s]?|objective[s]?|purpose|high[- ]level)\b",
        q,
    ):
        return QueryIntent.OVERVIEW

    # 5. Methodology / System Architecture
    if re.search(
        r"\b(how (does|do|is|to)|methodology|method[s]?|algorithm[s]?|architecture|implementation|"
        r"approach|technique|pipeline|design of)\b",
        q,
    ):
        return QueryIntent.METHODOLOGY

    return QueryIntent.GENERAL



def compute_section_adjustment(
    intent: QueryIntent,
    section: SectionType,
    config: Optional[RankingConfig] = None,
) -> float:
    """Compute additive score adjustment based on query intent and passage section type."""
    cfg = config or RankingConfig()
    if not cfg.enabled:
        return 0.0

    # Handle references separately
    if section == SectionType.REFERENCES:
        if intent == QueryIntent.CITATION:
            return cfg.reference_citation_boost
        return -abs(cfg.reference_penalty)

    # Section boosts based on query intent
    if intent == QueryIntent.OVERVIEW:
        if section == SectionType.ABSTRACT:
            return cfg.abstract_boost
        if section == SectionType.INTRODUCTION:
            return cfg.intro_boost
        if section == SectionType.CONCLUSION:
            return cfg.conclusion_boost

    elif intent == QueryIntent.METHODOLOGY:
        if section == SectionType.METHODOLOGY:
            return cfg.methodology_boost

    elif intent == QueryIntent.RESULTS:
        if section == SectionType.RESULTS:
            return cfg.results_boost

    elif intent == QueryIntent.LIMITATIONS:
        if section in (SectionType.LIMITATIONS, SectionType.CONCLUSION):
            return cfg.limitations_boost

    return 0.0


class Retriever(ABC):
    """Abstract interface for passage retrieval."""

    @abstractmethod
    def retrieve(
        self,
        query: str,
        chunks: list[TextChunk],
        vectors: list[list[float]],
        top_k: int = 5,
        source_identifier: str = "",
        ranking_config: Optional[RankingConfig] = None,
    ) -> list[RetrievedPassage]:
        """Rank and retrieve the top-k passages most similar to the query."""
        pass

    def retrieve_batch(
        self,
        queries: list[str],
        chunks: list[TextChunk],
        vectors: list[list[float]],
        top_k: int = 5,
        source_identifier: str = "",
        ranking_config: Optional[RankingConfig] = None,
    ) -> list[list[RetrievedPassage]]:
        """Rank and retrieve the top-k passages for multiple queries, batching query embeddings."""
        return [
            self.retrieve(
                query=q,
                chunks=chunks,
                vectors=vectors,
                top_k=top_k,
                source_identifier=source_identifier,
                ranking_config=ranking_config,
            )
            for q in queries
        ]


class SemanticRetriever(Retriever):
    """Cosine similarity retriever with intent-driven, section-aware ranking."""

    def __init__(
        self,
        embedding_service: EmbeddingService,
        ranking_config: Optional[RankingConfig] = None,
    ) -> None:
        self.embedding_service = embedding_service
        self.ranking_config = ranking_config or RankingConfig()

    def retrieve_batch(
        self,
        queries: list[str],
        chunks: list[TextChunk],
        vectors: list[list[float]],
        top_k: int = 5,
        source_identifier: str = "",
        ranking_config: Optional[RankingConfig] = None,
    ) -> list[list[RetrievedPassage]]:
        """Rank and retrieve top-k passages for multiple queries using a single batched query embedding request."""
        if not queries:
            return []

        if not chunks or not vectors or len(chunks) == 0:
            return [[] for _ in queries]

        if len(chunks) != len(vectors):
            raise ValueError(
                f"Mismatch: received {len(chunks)} chunks and {len(vectors)} vectors."
            )

        # Batch embed all queries in a single API call (subject to rate limiting & batch tokens)
        query_vectors = self.embedding_service.embed_queries(queries)
        return self.rank_vectors(queries, query_vectors, chunks, vectors, top_k,
                                 source_identifier, ranking_config)

    def rank_vectors(
        self, queries: list[str], query_vectors: list[list[float]],
        chunks: list[TextChunk], vectors: list[list[float]], top_k: int = 5,
        source_identifier: str = "", ranking_config: Optional[RankingConfig] = None,
        *, deduplicate: bool = True,
    ) -> list[list[RetrievedPassage]]:
        """Existing batch cosine/section scoring, also usable with validated query vectors.

        Hybrid needs every chunk's real cosine, including sparse-only candidates.
        Ordinary dense retrieval retains the existing exact-content deduplication.
        """
        if not queries:
            return []
        if not chunks or not vectors or len(chunks) != len(vectors):
            raise ValueError("Chunk/vector mapping mismatch")
        validate_vectors(vectors, len(chunks), len(vectors[0]))
        validate_vectors(query_vectors, len(queries), len(vectors[0]))

        doc_matrix = np.array(vectors, dtype=np.float32)
        doc_norms = np.linalg.norm(doc_matrix, axis=1)
        if not np.isfinite(doc_norms).all() or (doc_norms == 0).any():
            raise ValueError("Invalid document vector magnitude")

        cfg = ranking_config or self.ranking_config
        results: list[list[RetrievedPassage]] = []

        for q_text, q_vec in zip(queries, query_vectors):
            q_clean = (q_text or "").strip()
            if not q_clean:
                results.append([])
                continue

            q = np.array(q_vec, dtype=np.float32)
            q_norm = float(np.linalg.norm(q))
            if not np.isfinite(q_norm):
                raise ValueError("Invalid query vector magnitude")
            if q_norm == 0.0:
                logger.warning("Query vector has zero magnitude.")
                results.append([])
                continue

            similarities = np.dot(doc_matrix, q) / (doc_norms * q_norm)
            query_intent = classify_query_intent(q_clean)

            adjusted_scores: list[float] = []
            section_types: list[SectionType] = []

            for idx, c in enumerate(chunks):
                raw_sim = float(similarities[idx])
                sec_type = classify_section_type(c.section_heading, c.text)
                adjustment = compute_section_adjustment(query_intent, sec_type, config=cfg)
                final_score = raw_sim + adjustment
                adjusted_scores.append(final_score)
                section_types.append(sec_type)

            scores_arr = np.array(adjusted_scores, dtype=np.float32)
            k = max(1, min(top_k, len(chunks)))
            if not np.isfinite(scores_arr).all():
                raise ValueError("Invalid retrieval ranking score")
            sorted_indices = np.argsort(scores_arr)[::-1]

            passages: list[RetrievedPassage] = []
            for idx in sorted_indices:
                c = chunks[idx]
                raw_score = float(similarities[idx])
                final_score = float(adjusted_scores[idx])
                sec_type = section_types[idx]
                passages.append(
                    RetrievedPassage(
                        chunk_id=c.chunk_id,
                        document_id=c.document_id,
                        text=c.text,
                        similarity_score=final_score,
                        raw_similarity=raw_score,
                        ranking_score=final_score,
                        section_type=sec_type.value,
                        query_intent=query_intent.value,
                        page_no=c.page_no,
                        page_numbers=c.page_numbers,
                        section_heading=c.section_heading,
                        source_identifier=source_identifier or c.document_id,
                        metadata=c.metadata,
                    )
                )
            results.append(diverse_passages(passages, k) if deduplicate else passages[:k])

        return results

    def retrieve(
        self,
        query: str,
        chunks: list[TextChunk],
        vectors: list[list[float]],
        top_k: int = 5,
        source_identifier: str = "",
        ranking_config: Optional[RankingConfig] = None,
    ) -> list[RetrievedPassage]:
        """Rank document chunks by cosine similarity with section-aware intent adjustments."""
        # 1. Defensive handling for empty query
        query_text = (query or "").strip()
        if not query_text:
            logger.debug("Retrieve called with empty query; returning empty list.")
            return []

        # 2. Defensive handling for empty document or chunks
        if not chunks or not vectors or len(chunks) == 0:
            logger.debug("Retrieve called with empty chunks/vectors; returning empty list.")
            return []

        if len(chunks) != len(vectors):
            raise ValueError(
                f"Mismatch: received {len(chunks)} chunks and {len(vectors)} vectors."
            )

        # 3. Embed user question with input_type="query"
        query_vector = self.embedding_service.embed_query(query_text)
        validate_vectors(vectors, len(chunks), len(vectors[0]))
        validate_vectors([query_vector], 1, len(vectors[0]))

        # 4. Compute raw cosine similarity against all chunk vectors
        q = np.array(query_vector, dtype=np.float32)
        q_norm = float(np.linalg.norm(q))
        if not np.isfinite(q_norm):
            raise ValueError("Invalid query vector magnitude")
        if q_norm == 0.0:
            logger.warning("Query vector has zero magnitude.")
            return []

        doc_matrix = np.array(vectors, dtype=np.float32)
        doc_norms = np.linalg.norm(doc_matrix, axis=1)
        if not np.isfinite(doc_norms).all() or (doc_norms == 0).any():
            raise ValueError("Invalid document vector magnitude")

        similarities = np.dot(doc_matrix, q) / (doc_norms * q_norm)

        # 5. Intent and Section-Aware Ranking Adjustment
        cfg = ranking_config or self.ranking_config
        query_intent = classify_query_intent(query_text)

        adjusted_scores: list[float] = []
        section_types: list[SectionType] = []

        for idx, c in enumerate(chunks):
            raw_sim = float(similarities[idx])
            sec_type = classify_section_type(c.section_heading, c.text)
            adjustment = compute_section_adjustment(query_intent, sec_type, config=cfg)
            final_score = raw_sim + adjustment
            adjusted_scores.append(final_score)
            section_types.append(sec_type)

        scores_arr = np.array(adjusted_scores, dtype=np.float32)

        # 6. Rank descending by adjusted ranking score and select top_k
        k = max(1, min(top_k, len(chunks)))
        if not np.isfinite(scores_arr).all():
            raise ValueError("Invalid retrieval ranking score")
        sorted_indices = np.argsort(scores_arr)[::-1]

        passages: list[RetrievedPassage] = []
        for idx in sorted_indices:
            c = chunks[idx]
            raw_score = float(similarities[idx])
            final_score = float(adjusted_scores[idx])
            sec_type = section_types[idx]
            passages.append(
                RetrievedPassage(
                    chunk_id=c.chunk_id,
                    document_id=c.document_id,
                    text=c.text,
                    similarity_score=final_score,
                    raw_similarity=raw_score,
                    ranking_score=final_score,
                    section_type=sec_type.value,
                    query_intent=query_intent.value,
                    page_no=c.page_no,
                    page_numbers=c.page_numbers,
                    section_heading=c.section_heading,
                    source_identifier=source_identifier or c.document_id,
                    metadata=c.metadata,
                )
            )

        passages = diverse_passages(passages, k)
        logger.info(
            "Retrieved top %d evidence passages (intent=%s)",
            len(passages),
            query_intent.value,
        )
        return passages



class SemanticRetrievalService:
    """Orchestrator coordinating layout chunking, local vector storage, and semantic retrieval.

    Decouples storage and retrieval while managing caching and invalidation lifecycle.
    """

    def __init__(
        self,
        embedding_service: EmbeddingService,
        vector_store: Optional[VectorStore] = None,
        chunker: Optional[DocumentChunker] = None,
        retriever: Optional[Retriever] = None,
    ) -> None:
        self.embedding_service = embedding_service
        self.vector_store = vector_store or LocalVectorStore()
        self.chunker = chunker or LayoutAwareChunker()
        # Imported lazily to keep the dense primitive independently usable.
        from src.hybrid_retrieval import HybridRetriever
        self.retriever = retriever or HybridRetriever(
            embedding_service, revision_id=getattr(self.vector_store, "revision_id", None))

    def get_cache_key(
        self,
        doc: ParsedDocument,
        config: Optional[ChunkingConfig] = None,
    ) -> str:
        """Compute composite cache key for document content, chunking, and embedding model."""
        cfg = config or self.chunker.default_config
        doc_content_hash = doc.compute_content_hash()
        chunk_config_hash = cfg.compute_config_hash()
        model_name = self.embedding_service.get_model_name()
        dimension = self.embedding_service.get_output_dimension()

        return self.vector_store.compute_cache_key(
            doc_content_hash=doc_content_hash,
            chunk_config_hash=chunk_config_hash,
            model_name=model_name,
            dimension=dimension,
        )

    def _index_metadata(self, doc: ParsedDocument, config: Optional[ChunkingConfig] = None) -> dict[str, Any]:
        cfg = config or self.chunker.default_config
        return {"title": doc.metadata.title, "num_pages": doc.metadata.num_pages,
                "model": self.embedding_service.get_model_name(),
                "dimension": self.embedding_service.get_output_dimension(),
                "content_hash": doc.compute_content_hash(), "config_hash": cfg.compute_config_hash()}

    def load_validated_index(self, doc: ParsedDocument, config: Optional[ChunkingConfig] = None) -> Optional[tuple[list[TextChunk], list[list[float]]]]:
        if doc.metadata.status != "success":
            return None
        cached = self.vector_store.load(doc.metadata.filename or "document.pdf", self.get_cache_key(doc, config))
        if cached is None:
            return None
        chunks, vectors, meta = cached
        expected = self.chunker.chunk(doc, config or self.chunker.default_config)
        if not expected or [c.to_dict() for c in chunks] != [c.to_dict() for c in expected] or meta != self._index_metadata(doc, config):
            logger.warning("Rejected index inconsistent with current document %s", doc.metadata.filename)
            return None
        return chunks, vectors

    def is_document_ready(self, doc: ParsedDocument, config: Optional[ChunkingConfig] = None) -> bool:
        return self.load_validated_index(doc, config) is not None

    def index_document(
        self,
        doc: ParsedDocument,
        config: Optional[ChunkingConfig] = None,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        wait_callback: Optional[Callable[[float, str], None]] = None,
    ) -> tuple[list[TextChunk], list[list[float]]]:
        """Index a document into the local vector store, supporting partial resumption.

        Stages:
        1. PDF extraction (assumed complete by caller)
        2. Text chunking
        3. Document embedding generation (with partial batch caching and rate-limit pacing)
        4. Saving embeddings
        5. Ready to search

        Args:
            doc: Parsed document domain model.
            config: Chunking configuration.
            progress_callback: Optional callback(completed_chunks, total_chunks, status_text).
            wait_callback: Optional callback(wait_seconds, reason_text) for rate limiter pacing.
        """
        cfg = config or self.chunker.default_config
        doc_id = doc.metadata.filename or "document.pdf"
        cache_key = self.get_cache_key(doc, cfg)
        dimension = self.embedding_service.get_output_dimension()

        # 1. Check full cache hit
        cached = self.load_validated_index(doc, cfg)
        if cached is not None:
            chunks, vectors = cached
            if progress_callback:
                progress_callback(len(chunks), len(chunks), "READY TO SEARCH (cached)")
            return chunks, vectors

        # 2. Stage 2: Text chunking
        if progress_callback:
            progress_callback(0, 0, "Chunking document text into layout-aware passages...")
        chunks = self.chunker.chunk(doc, cfg)
        if doc.metadata.status != "success":
            raise ValueError("Cannot index a failed or partial extraction.")
        validate_chunks(chunks, doc_id.replace(" ", "_"))

        total_chunks = len(chunks)

        # 3. Check for existing partial cache to resume interrupted indexing
        partial = self.vector_store.load_partial(doc_id, cache_key)
        vectors: list[list[float]] = []
        start_idx = 0

        if partial is not None:
            partial_chunks, partial_vectors, partial_meta = partial
            # Verify partial chunks match prefix of current chunks
            if partial_meta == self._index_metadata(doc, cfg) and len(partial_chunks) <= len(chunks) and all(
                pc.to_dict() == c.to_dict() for pc, c in zip(partial_chunks, chunks[: len(partial_chunks)])
            ):
                start_idx = len(partial_vectors)
                vectors = list(partial_vectors)
                logger.info(
                    "Resuming indexing for '%s' from chunk %d/%d using partial cache",
                    doc_id,
                    start_idx,
                    total_chunks,
                )

        # 4. Stage 3: Embedding generation
        if start_idx < total_chunks:
            remaining_chunks = chunks[start_idx:]
            remaining_texts = [c.get_embedding_text() for c in remaining_chunks]

            # Batch chunks to persist partial progress regularly and respect rate limits
            BATCH_CHUNK_SIZE = 50
            for i in range(0, len(remaining_texts), BATCH_CHUNK_SIZE):
                batch = remaining_texts[i : i + BATCH_CHUNK_SIZE]
                if progress_callback:
                    progress_callback(
                        len(vectors),
                        total_chunks,
                        f"Generating embeddings: chunks {len(vectors) + 1}-{min(total_chunks, len(vectors) + len(batch))} of {total_chunks}...",
                    )

                batch_embeddings = self.embedding_service.embed_documents(
                    batch,
                    wait_callback=wait_callback,
                )
                validate_vectors(batch_embeddings, len(batch), dimension)
                vectors.extend(batch_embeddings)

                # Persist partial progress after each completed batch
                self.vector_store.save_partial(
                    doc_id=doc_id,
                    cache_key=cache_key,
                    chunks=chunks[: len(vectors)],
                    vectors=vectors,
                    metadata=self._index_metadata(doc, cfg),
                )
                if progress_callback:
                    progress_callback(
                        len(vectors),
                        total_chunks,
                        f"Indexed {len(vectors)}/{total_chunks} chunks",
                    )

        # 5. Stage 4 & 5: Save final embeddings and mark ready
        if progress_callback:
            progress_callback(total_chunks, total_chunks, "Persisting embeddings to storage...")

        self.vector_store.save(
            doc_id=doc_id,
            cache_key=cache_key,
            chunks=chunks,
            vectors=vectors,
            metadata=self._index_metadata(doc, cfg),
        )
        self.vector_store.delete_partial(doc_id, cache_key)

        if progress_callback:
            progress_callback(total_chunks, total_chunks, "READY TO SEARCH")

        return chunks, vectors

    def get_or_index_document(
        self,
        doc: ParsedDocument,
        config: Optional[ChunkingConfig] = None,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        wait_callback: Optional[Callable[[float, str], None]] = None,
    ) -> tuple[list[TextChunk], list[list[float]]]:
        """Backward-compatible entry point delegating to index_document."""
        return self.index_document(
            doc=doc,
            config=config,
            progress_callback=progress_callback,
            wait_callback=wait_callback,
        )

    def find_evidence(
        self,
        query: str,
        doc: ParsedDocument,
        top_k: int = 5,
        config: Optional[ChunkingConfig] = None,
        require_ready: bool = False,
        ranking_config: Optional[RankingConfig] = None,
    ) -> list[RetrievedPassage]:
        """Historical list interface over the shared diagnostic retrieval path."""
        return self.find_evidence_with_diagnostics(query, doc, top_k, config,
                                                  require_ready, ranking_config).passages

    def find_evidence_with_diagnostics(
        self, query: str, doc: ParsedDocument, top_k: int = 5,
        config: Optional[ChunkingConfig] = None, require_ready: bool = False,
        ranking_config: Optional[RankingConfig] = None,
    ) -> RetrievalResult:
        """Find the top-k most relevant evidence passages for a query within a document.

        When the document is ready, loads chunks and vectors from local cache without
        re-embedding document chunks.
        """
        query_text = (query or "").strip()
        if not query_text:
            return RetrievalResult([])

        if not doc.elements:
            return RetrievalResult([])

        if require_ready:
            cached = self.load_validated_index(doc, config)
            if cached is None:
                raise RuntimeError("Document is not indexed or indexing has not completed; index is missing or invalid. Reindex before searching.")
            chunks, vectors = cached
        else:
            chunks, vectors = self.get_or_index_document(doc, config=config)
        if not chunks or not vectors:
            return RetrievalResult([])

        from src.hybrid_retrieval import HybridRetriever
        if isinstance(self.retriever, HybridRetriever):
            return self.retriever.retrieve_with_diagnostics(query_text, chunks, vectors, top_k,
                doc.metadata.filename, ranking_config)
        return RetrievalResult(self.retriever.retrieve(
            query=query_text,
            chunks=chunks,
            vectors=vectors,
            top_k=top_k,
            source_identifier=doc.metadata.filename,
            ranking_config=ranking_config,
        ))

    def retrieve(
        self,
        query: str,
        chunks: list[TextChunk],
        vectors: list[list[float]],
        top_k: int = 5,
        source_identifier: str = "",
        ranking_config: Optional[RankingConfig] = None,
    ) -> list[RetrievedPassage]:
        """Convenience method delegating single query retrieval directly to self.retriever."""
        return self.retriever.retrieve(
            query=query,
            chunks=chunks,
            vectors=vectors,
            top_k=top_k,
            source_identifier=source_identifier,
            ranking_config=ranking_config,
        )

    def select_evidence(self, query: str, doc: ParsedDocument, top_k: int = 5) -> EvidencePlan:
        """Fresh bounded retrieval for explicit parts, sharing one validated revision."""
        parts = question_parts(query)
        if len(parts) == 1:
            results = [self.find_evidence_with_diagnostics(query, doc, top_k=top_k, require_ready=True)]
        else:
            index = self.load_validated_index(doc)
            if index is None:
                raise RuntimeError("Document index unavailable")
            results = self.retrieve_batch_with_diagnostics(parts, *index, top_k=top_k,
                source_identifier=doc.metadata.filename)
        plan = plan_evidence(query, [r.passages for r in results], top_k)
        if all(r.diagnostics for r in results):
            from src.hybrid_retrieval import combine_diagnostics
            plan.retrieval_diagnostics = combine_diagnostics(results, len(plan.passages))
        return plan

    def retrieve_batch_with_diagnostics(
        self, queries: list[str], chunks: list[TextChunk], vectors: list[list[float]],
        top_k: int = 5, source_identifier: str = "",
        ranking_config: Optional[RankingConfig] = None,
    ) -> list[RetrievalResult]:
        from src.hybrid_retrieval import HybridRetriever
        if isinstance(self.retriever, HybridRetriever):
            return self.retriever.retrieve_batch_with_diagnostics(queries, chunks, vectors, top_k,
                                                                 source_identifier, ranking_config)
        return [RetrievalResult(p) for p in self.retriever.retrieve_batch(queries, chunks, vectors,
            top_k, source_identifier, ranking_config)]

    def retrieve_batch(
        self,
        queries: list[str],
        chunks: list[TextChunk],
        vectors: list[list[float]],
        top_k: int = 5,
        source_identifier: str = "",
        ranking_config: Optional[RankingConfig] = None,
    ) -> list[list[RetrievedPassage]]:
        """Convenience method delegating batched queries retrieval to self.retriever."""
        return self.retriever.retrieve_batch(
            queries=queries,
            chunks=chunks,
            vectors=vectors,
            top_k=top_k,
            source_identifier=source_identifier,
            ranking_config=ranking_config,
        )

