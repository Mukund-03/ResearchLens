"""Unit tests for semantic retrieval and evidence ranking (src/retrieval.py)."""

from __future__ import annotations

import tempfile
import unittest
from unittest.mock import MagicMock

from src.models import (
    DocumentElement,
    DocumentMetadata,
    ElementType,
    ParsedDocument,
    TextChunk,
)
from src.retrieval import SemanticRetriever, SemanticRetrievalService
from src.storage import LocalVectorStore


class TestSemanticRetriever(unittest.TestCase):
    """Test suite verifying cosine similarity ranking, top-k selection, and edge case safety."""

    def setUp(self) -> None:
        self.mock_embedding_service = MagicMock()
        self.mock_embedding_service.get_model_name.return_value = "jina-embeddings-v5-text-small"
        self.mock_embedding_service.get_output_dimension.return_value = 4

        self.retriever = SemanticRetriever(
            embedding_service=self.mock_embedding_service
        )

        # 4-dimensional mock chunks
        self.chunks = [
            TextChunk(
                chunk_id="chunk_0",
                document_id="paper.pdf",
                text="Passage 0: Unrelated topic on neural networks.",
                page_no=1,
                section_heading="1. Introduction",
            ),
            TextChunk(
                chunk_id="chunk_1",
                document_id="paper.pdf",
                text="Passage 1: Exact match on AES-256 encryption.",
                page_no=2,
                section_heading="2. Methodology",
            ),
            TextChunk(
                chunk_id="chunk_2",
                document_id="paper.pdf",
                text="Passage 2: Moderate relevance on cryptography.",
                page_no=3,
                section_heading="3. Results",
            ),
        ]
        # Vectors where chunk_1 is parallel to query [1, 0, 0, 0]
        self.vectors = [
            [0.0, 1.0, 0.0, 0.0],  # Orthogonal to [1, 0, 0, 0] -> similarity 0.0
            [1.0, 0.0, 0.0, 0.0],  # Parallel to [1, 0, 0, 0] -> similarity 1.0
            [0.7071, 0.7071, 0.0, 0.0],  # Cosine similarity ~0.707
        ]

    def test_ranking_by_cosine_similarity(self) -> None:
        """Chunks must be ranked by cosine similarity in descending order."""
        self.mock_embedding_service.embed_query.return_value = [1.0, 0.0, 0.0, 0.0]

        passages = self.retriever.retrieve(
            query="AES encryption",
            chunks=self.chunks,
            vectors=self.vectors,
            top_k=3,
            source_identifier="paper.pdf",
        )

        self.assertEqual(len(passages), 3)
        # chunk_1 must be ranked #1 with similarity 1.0
        self.assertEqual(passages[0].chunk_id, "chunk_1")
        self.assertAlmostEqual(passages[0].similarity_score, 1.0, places=4)
        self.assertEqual(
            passages[0].text, "Passage 1: Exact match on AES-256 encryption."
        )
        self.assertEqual(passages[0].section_heading, "2. Methodology")
        self.assertEqual(passages[0].page_no, 2)
        self.assertEqual(passages[0].source_identifier, "paper.pdf")

        # chunk_2 must be ranked #2 with similarity ~0.7071
        self.assertEqual(passages[1].chunk_id, "chunk_2")
        self.assertAlmostEqual(passages[1].similarity_score, 0.7071, places=3)

        # chunk_0 must be ranked #3 with similarity 0.0
        self.assertEqual(passages[2].chunk_id, "chunk_0")
        self.assertAlmostEqual(passages[2].similarity_score, 0.0, places=4)

    def test_top_5_limit(self) -> None:
        """When 10 chunks exist, retriever with default top_k=5 returns exactly 5 passages."""
        import math

        many_chunks = [
            TextChunk(
                chunk_id=f"chunk_{i}",
                document_id="doc.pdf",
                text=f"Text {i}",
                page_no=i,
            )
            for i in range(10)
        ]
        # Vectors with strictly decreasing cosine similarities to [1, 0, 0, 0]
        # (chunk_0 has angle 0 deg -> sim 1.0, chunk_9 has angle 81 deg -> sim ~0.15)
        many_vectors = [
            [math.cos(math.radians(i * 9)), math.sin(math.radians(i * 9)), 0.0, 0.0]
            for i in range(10)
        ]
        self.mock_embedding_service.embed_query.return_value = [1.0, 0.0, 0.0, 0.0]

        passages = self.retriever.retrieve(
            query="test",
            chunks=many_chunks,
            vectors=many_vectors,
            top_k=5,
        )

        self.assertEqual(len(passages), 5)
        # Should be chunks 0 through 4
        self.assertEqual([p.chunk_id for p in passages], [f"chunk_{i}" for i in range(5)])

    def test_empty_query_safe(self) -> None:
        """Empty query returns empty list and avoids calling embedding service."""
        passages_empty = self.retriever.retrieve(
            query="",
            chunks=self.chunks,
            vectors=self.vectors,
        )
        passages_whitespace = self.retriever.retrieve(
            query="   \t\n  ",
            chunks=self.chunks,
            vectors=self.vectors,
        )
        self.assertEqual(passages_empty, [])
        self.assertEqual(passages_whitespace, [])
        self.mock_embedding_service.embed_query.assert_not_called()

    def test_empty_document_safe(self) -> None:
        """Retrieving over empty chunks returns empty list safely."""
        self.assertEqual(self.retriever.retrieve("query", [], []), [])
        self.mock_embedding_service.embed_query.assert_not_called()

    def test_zero_vector_edge_case(self) -> None:
        """Zero query vector or chunk vectors must not trigger division by zero."""
        self.mock_embedding_service.embed_query.return_value = [0.0, 0.0, 0.0, 0.0]
        passages = self.retriever.retrieve(
            query="query",
            chunks=self.chunks,
            vectors=self.vectors,
        )
        self.assertEqual(passages, [])

    def test_cosine_similarity_serialization_and_precision(self) -> None:
        """Verify cosine similarity calculation with known vectors survives JSON serialization."""
        import json
        self.mock_embedding_service.embed_query.return_value = [1.0, 0.0, 0.0, 0.0]

        passages = self.retriever.retrieve(
            query="AES encryption",
            chunks=self.chunks,
            vectors=self.vectors,
            top_k=3,
            source_identifier="paper.pdf",
        )

        self.assertEqual(len(passages), 3)
        # Verify chunk_1 parallel vector
        p1 = passages[0]
        self.assertAlmostEqual(p1.raw_similarity, 1.0, places=4)
        p1_dict = p1.to_dict()
        self.assertIn("cosine_similarity", p1_dict)
        self.assertAlmostEqual(p1_dict["cosine_similarity"], 1.0, places=4)
        self.assertAlmostEqual(p1_dict["raw_similarity"], 1.0, places=4)

        # Verify chunk_2 45-degree vector: cos(45 deg) = 1/sqrt(2) ~ 0.7071
        p2 = passages[1]
        self.assertAlmostEqual(p2.raw_similarity, 0.7071, places=3)
        p2_dict = p2.to_dict()
        self.assertIn("cosine_similarity", p2_dict)
        self.assertAlmostEqual(p2_dict["cosine_similarity"], 0.7071, places=3)

        # Verify JSON round-trip serialization preserves scores without defaulting to 0.00
        serialized = json.dumps(p2_dict)
        deserialized = json.loads(serialized)
        self.assertGreater(deserialized["cosine_similarity"], 0.70)
        self.assertNotEqual(deserialized["cosine_similarity"], 0.0)


class TestSemanticRetrievalService(unittest.TestCase):
    """Test suite verifying end-to-end caching and retrieval orchestration."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = LocalVectorStore(cache_dir=self.temp_dir.name)

        self.mock_embedding_service = MagicMock()
        self.mock_embedding_service.get_model_name.return_value = "jina-embeddings-v5-text-small"
        self.mock_embedding_service.get_output_dimension.return_value = 2

        self.service = SemanticRetrievalService(
            embedding_service=self.mock_embedding_service,
            vector_store=self.store,
        )

        self.doc = ParsedDocument(
            metadata=DocumentMetadata(
                filename="quantum_paper.pdf",
                file_size_bytes=4096,
                num_pages=1,
                title="Quantum Protocols",
            ),
            elements=[
                DocumentElement(
                    id="sec_1",
                    element_type=ElementType.SECTION_HEADER,
                    raw_label="section_header",
                    text="1. Protocol Analysis",
                    page_no=1,
                ),
                DocumentElement(
                    id="p_1",
                    element_type=ElementType.PARAGRAPH,
                    raw_label="paragraph",
                    text="BB84 guarantees unconditional security through quantum mechanics.",
                    page_no=1,
                ),
            ],
            full_markdown="# 1. Protocol Analysis\n\nBB84 guarantees unconditional security.",
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_end_to_end_find_evidence_with_caching(self) -> None:
        """First call embeds and caches; second call reuses cache without re-embedding document."""
        self.mock_embedding_service.embed_documents.return_value = [[1.0, 0.0]]
        self.mock_embedding_service.embed_query.return_value = [1.0, 0.0]

        # 1. First retrieval call
        results1 = self.service.find_evidence("quantum security", self.doc, top_k=5)

        self.assertEqual(len(results1), 1)
        self.assertEqual(results1[0].section_heading, "1. Protocol Analysis")
        self.assertIn("BB84 guarantees", results1[0].text)
        self.mock_embedding_service.embed_documents.assert_called_once()

        # 2. Second retrieval call for different query on same unchanged document
        self.mock_embedding_service.embed_documents.reset_mock()
        self.mock_embedding_service.embed_query.return_value = [0.9, 0.1]

        results2 = self.service.find_evidence("BB84 mechanics", self.doc, top_k=5)

        self.assertEqual(len(results2), 1)
        # embed_documents must NOT have been called again (cache hit!)
        self.mock_embedding_service.embed_documents.assert_not_called()
        # embed_query was called for the new question
        self.assertEqual(self.mock_embedding_service.embed_query.call_count, 2)

    def test_indexing_lifecycle_ready_and_search_blocking(self) -> None:
        """Document must be marked ready after indexing; search is blocked if require_ready=True."""
        # 1. Before indexing, document is not ready
        self.assertFalse(self.service.is_document_ready(self.doc))

        # 2. Searching with require_ready=True must raise RuntimeError
        with self.assertRaises(RuntimeError) as ctx:
            self.service.find_evidence("quantum security", self.doc, require_ready=True)
        self.assertIn("not indexed or indexing has not completed", str(ctx.exception))

        # 3. Explicitly index document
        self.mock_embedding_service.embed_documents.return_value = [[1.0, 0.0]]
        progress_events: list[tuple[int, int, str]] = []

        chunks, vectors = self.service.index_document(
            doc=self.doc,
            progress_callback=lambda c, t, s: progress_events.append((c, t, s)),
        )

        self.assertEqual(len(chunks), 1)
        self.assertEqual(len(vectors), 1)
        self.assertTrue(self.service.is_document_ready(self.doc))
        self.assertTrue(any("READY TO SEARCH" in s for _, _, s in progress_events))

        # 4. Search now succeeds with require_ready=True and only calls embed_query
        self.mock_embedding_service.embed_documents.reset_mock()
        self.mock_embedding_service.embed_query.return_value = [1.0, 0.0]

        results = self.service.find_evidence("quantum security", self.doc, require_ready=True)
        self.assertEqual(len(results), 1)
        self.mock_embedding_service.embed_documents.assert_not_called()
        self.mock_embedding_service.embed_query.assert_called_once_with("quantum security")

    def test_partial_indexing_resumption(self) -> None:
        """When partial cache exists, indexing resumes from unfinished chunk without re-embedding completed ones."""
        # Setup document with 2 distinct paragraphs
        two_para_doc = ParsedDocument(
            metadata=DocumentMetadata(filename="two_chunks.pdf", file_size_bytes=1024, num_pages=1),
            elements=[
                DocumentElement(
                    id="sec_1",
                    element_type=ElementType.SECTION_HEADER,
                    raw_label="section_header",
                    text="1. Symmetric Encryption",
                    page_no=1,
                ),
                DocumentElement(
                    id="p_1",
                    element_type=ElementType.PARAGRAPH,
                    raw_label="paragraph",
                    text="First paragraph about AES encryption.",
                    page_no=1,
                ),
                DocumentElement(
                    id="sec_2",
                    element_type=ElementType.SECTION_HEADER,
                    raw_label="section_header",
                    text="2. Asymmetric Cryptography",
                    page_no=1,
                ),
                DocumentElement(
                    id="p_2",
                    element_type=ElementType.PARAGRAPH,
                    raw_label="paragraph",
                    text="Second paragraph about RSA public key cryptography.",
                    page_no=1,
                ),
            ],
            full_markdown="## 1. Symmetric Encryption\nFirst paragraph about AES encryption.\n\n## 2. Asymmetric Cryptography\nSecond paragraph about RSA.",
        )

        # Chunk the document to inspect the chunks
        all_chunks = self.service.chunker.chunk(two_para_doc)
        self.assertEqual(len(all_chunks), 2)

        # Pre-populate partial cache with ONLY chunk 0
        cache_key = self.service.get_cache_key(two_para_doc)
        self.service.vector_store.save_partial(
            doc_id="two_chunks.pdf",
            cache_key=cache_key,
            chunks=[all_chunks[0]],
            vectors=[[0.1, 0.2]],
            metadata=self.service._index_metadata(two_para_doc),
        )

        # Now run index_document: it must only call embed_documents for the SECOND chunk!
        self.mock_embedding_service.embed_documents.return_value = [[0.3, 0.4]]

        chunks, vectors = self.service.index_document(two_para_doc)

        self.assertEqual(len(chunks), 2)
        self.assertEqual(len(vectors), 2)
        # Vector 0 comes from partial cache, vector 1 comes from embed_documents
        self.assertEqual(vectors[0], [0.1, 0.2])
        self.assertEqual(vectors[1], [0.3, 0.4])

        # Verify embed_documents was called with only 1 text (the second chunk), not both!
        self.mock_embedding_service.embed_documents.assert_called_once()
        called_texts = self.mock_embedding_service.embed_documents.call_args[0][0]
        self.assertEqual(len(called_texts), 1)
        self.assertEqual(called_texts[0], all_chunks[1].get_embedding_text())
        self.assertEqual(chunks[1].text, all_chunks[1].text)

        # Document must now be marked ready and partial cache deleted
        self.assertTrue(self.service.is_document_ready(two_para_doc))
        self.assertIsNone(self.service.vector_store.load_partial("two_chunks.pdf", cache_key))

    def test_semantic_retrieval_service_retriever_interface(self) -> None:
        """Verify SemanticRetrievalService exposes .retriever (Retriever) and .retrieve / .retrieve_batch."""
        self.assertTrue(hasattr(self.service, "retriever"))
        self.assertTrue(hasattr(self.service, "retrieve"))
        self.assertTrue(hasattr(self.service, "retrieve_batch"))

        # Verify calling retrieve_batch uses batched query embeddings and does not re-embed document vectors
        self.mock_embedding_service.embed_queries.return_value = [
            [1.0, 0.0],
            [0.0, 1.0],
        ]

        chunks = [
            TextChunk(chunk_id="c1", document_id="doc.pdf", text="Passage 1", page_no=1),
            TextChunk(chunk_id="c2", document_id="doc.pdf", text="Passage 2", page_no=2),
        ]
        vectors = [
            [1.0, 0.0],
            [0.0, 1.0],
        ]

        batch_results = self.service.retrieve_batch(
            queries=["query 1", "query 2"],
            chunks=chunks,
            vectors=vectors,
            top_k=2,
            source_identifier="doc.pdf",
        )

        self.assertEqual(len(batch_results), 2)
        # Query 1 is parallel to chunk 1
        self.assertEqual(batch_results[0][0].chunk_id, "c1")
        # Query 2 is parallel to chunk 2
        self.assertEqual(batch_results[1][0].chunk_id, "c2")

        # embed_documents was NEVER called (document embeddings reused!)
        self.mock_embedding_service.embed_documents.assert_not_called()
        self.mock_embedding_service.embed_queries.assert_called_once_with(["query 1", "query 2"])


if __name__ == "__main__":
    unittest.main()
