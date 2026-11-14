"""Retrieval evaluation framework and regression test suite.

Evaluates semantic evidence retrieval quality, section-aware ranking, query intent classification,
reference handling, and score transparency using an offline deterministic paper corpus.
"""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock
import numpy as np

from src.models import RetrievedPassage, TextChunk
from src.retrieval import (
    QueryIntent,
    RankingConfig,
    SectionType,
    SemanticRetriever,
    classify_query_intent,
    classify_section_type,
    compute_section_adjustment,
)


def create_unit_vector(dimension: int, primary_index: int, noise_scale: float = 0.0) -> list[float]:
    """Create a normalized vector with energy concentrated at primary_index."""
    vec = np.zeros(dimension, dtype=np.float32)
    vec[primary_index] = 1.0
    if noise_scale > 0.0:
        vec += np.full(dimension, noise_scale, dtype=np.float32)
    norm = float(np.linalg.norm(vec))
    return (vec / norm).tolist()


class TestRetrievalEvaluation(unittest.TestCase):
    """Retrieval evaluation suite on a deterministic academic paper corpus."""

    def setUp(self) -> None:
        self.mock_embedding_service = MagicMock()
        self.mock_embedding_service.get_model_name.return_value = "jina-embeddings-v5-text-small"
        self.mock_embedding_service.get_output_dimension.return_value = 8

        self.retriever = SemanticRetriever(
            embedding_service=self.mock_embedding_service
        )

        # 6 Chunks representing an entire research paper
        self.doc_id = "two_stage_encryption.pdf"

        # 1. Abstract: Note that in IEEE style, section_heading may be the title or None,
        # but text starts with 'Abstract —'
        self.chunk_abstract = TextChunk(
            chunk_id="chunk_001_abstract",
            document_id=self.doc_id,
            text=(
                "Abstract — The research introduces a two-stage encryption approach, integrating "
                "AES-256 and RSA algorithms, to bolster the security of web-based databases against "
                "SQL Injection attacks. The primary objective is to enhance data security for plaintext."
            ),
            page_no=1,
            page_numbers=[1],
            section_heading="TWO-STAGE ENCRYPTION FOR STRENGTHENING DATA SECURITY",
        )

        # 2. Introduction
        self.chunk_intro = TextChunk(
            chunk_id="chunk_002_intro",
            document_id=self.doc_id,
            text=(
                "In the ever evolving realm of database encryption, this study introduces a two-stage "
                "encryption scheme integrating robust AES-256 and RSA methodologies. This approach "
                "reinforces data security and enhances resilience against SQL injection."
            ),
            page_no=2,
            page_numbers=[2],
            section_heading="I. INTRODUCTION",
        )

        # 3. Methodology
        self.chunk_method = TextChunk(
            chunk_id="chunk_003_method",
            document_id=self.doc_id,
            text=(
                "This stage details the system architecture and implementation. AES-256 symmetric cipher "
                "encrypts sensitive table columns, while 2048-bit RSA encrypts the symmetric session keys."
            ),
            page_no=3,
            page_numbers=[3, 4],
            section_heading="II. MODELLING SYSTEM AND METHODOLOGY",
        )

        # 4. Results
        self.chunk_results = TextChunk(
            chunk_id="chunk_004_results",
            document_id=self.doc_id,
            text=(
                "Experimental evaluation shows query execution overhead was measured at 12ms per transaction. "
                "The two-stage scheme achieved 99.8% detection of malicious payloads with negligible throughput drop."
            ),
            page_no=5,
            page_numbers=[5],
            section_heading="III. EXPERIMENTAL RESULTS AND PERFORMANCE",
        )

        # 5. Conclusion & Limitations
        self.chunk_conclusion = TextChunk(
            chunk_id="chunk_005_conclusion",
            document_id=self.doc_id,
            text=(
                "In conclusion, the two-stage encryption method demonstrates effective database protection. "
                "However, a key limitation identified is the public-private key pair generation overhead. "
                "Future work should explore index optimization to reduce retrieval latency."
            ),
            page_no=6,
            page_numbers=[6],
            section_heading="IV. CONCLUSION AND FUTURE WORK",
        )

        # 6. References
        self.chunk_references = TextChunk(
            chunk_id="chunk_006_references",
            document_id=self.doc_id,
            text=(
                "[1] Y. Ma, 'The Research on MySQL Security Baseline,' 2017.\n"
                "[2] D. D. Manuel, 'CyberTOMP: Systematic Framework to Manage Asset-Focused Cybersecurity,' 2022.\n"
                "[3] M. Amin, 'Review of SQL Injection: Problems and Prevention,' 2019."
            ),
            page_no=7,
            page_numbers=[7],
            section_heading="REFERENCES",
        )

        self.paper_chunks = [
            self.chunk_abstract,
            self.chunk_intro,
            self.chunk_method,
            self.chunk_results,
            self.chunk_conclusion,
            self.chunk_references,
        ]

    def test_section_classification_heuristics(self) -> None:
        """Section classifier correctly identifies all paper sections including edge cases."""
        # Standard headings
        self.assertEqual(classify_section_type("I. INTRODUCTION"), SectionType.INTRODUCTION)
        self.assertEqual(classify_section_type("II. METHODOLOGY"), SectionType.METHODOLOGY)
        self.assertEqual(classify_section_type("A. MODELLING SYSTEM"), SectionType.METHODOLOGY)
        self.assertEqual(classify_section_type("III. EXPERIMENTS & RESULTS"), SectionType.RESULTS)
        self.assertEqual(classify_section_type("IV. CONCLUSION"), SectionType.CONCLUSION)
        self.assertEqual(classify_section_type("V. LIMITATIONS AND FUTURE WORK"), SectionType.LIMITATIONS)
        self.assertEqual(classify_section_type("REFERENCES"), SectionType.REFERENCES)
        self.assertEqual(classify_section_type("BIBLIOGRAPHY"), SectionType.REFERENCES)

        # Abstract when section_heading is the paper title but text begins with 'Abstract —'
        self.assertEqual(
            classify_section_type(
                heading="TWO-STAGE ENCRYPTION FOR DATA SECURITY",
                text="Abstract — The research introduces a two-stage approach...",
            ),
            SectionType.ABSTRACT,
        )

        # Missing heading with citation text
        self.assertEqual(
            classify_section_type(
                heading=None,
                text="References\n[1] Smith et al.",
            ),
            SectionType.REFERENCES,
        )

        # None or generic headings
        self.assertEqual(classify_section_type(None, "Standard body text here"), SectionType.OTHER)
        self.assertEqual(classify_section_type("", "Standard body text here"), SectionType.OTHER)

    def test_query_intent_classification(self) -> None:
        """Query intent classifier correctly categorizes various research queries."""
        # Overview
        self.assertEqual(classify_query_intent("what is this research paper about?"), QueryIntent.OVERVIEW)
        self.assertEqual(classify_query_intent("Summarize the paper's main contributions"), QueryIntent.OVERVIEW)
        self.assertEqual(classify_query_intent("what is the primary objective of this study?"), QueryIntent.OVERVIEW)

        # Methodology
        self.assertEqual(classify_query_intent("how does the encryption algorithm work?"), QueryIntent.METHODOLOGY)
        self.assertEqual(classify_query_intent("what is the proposed system architecture?"), QueryIntent.METHODOLOGY)

        # Results
        self.assertEqual(classify_query_intent("what are the experimental results and throughput?"), QueryIntent.RESULTS)
        self.assertEqual(classify_query_intent("performance benchmark findings"), QueryIntent.RESULTS)

        # Limitations
        self.assertEqual(classify_query_intent("what are the limitations of this approach?"), QueryIntent.LIMITATIONS)
        self.assertEqual(classify_query_intent("what future work or challenges are discussed?"), QueryIntent.LIMITATIONS)

        # Citations
        self.assertEqual(classify_query_intent("what references are cited in the paper?"), QueryIntent.CITATION)
        self.assertEqual(classify_query_intent("who authored the MySQL security baseline paper?"), QueryIntent.CITATION)
        self.assertEqual(classify_query_intent("prior literature cited"), QueryIntent.CITATION)

        # General
        self.assertEqual(classify_query_intent("AES key size 256 bits"), QueryIntent.GENERAL)

    def test_broad_overview_query_ranks_abstract_above_references(self) -> None:
        """For 'what is this research paper about?', Abstract and Conclusion must outrank References.

        Simulates the exact observed scores from production:
        - Intro: 0.2658
        - References: 0.2113
        - Abstract: 0.2013
        - Conclusion: 0.1969
        """
        # Vectors designed so raw cosine similarity exactly reproduces the production scores:
        # dot([sim, sqrt(1-sim^2)], [1, 0]) = sim
        def make_vec(sim: float) -> list[float]:
            return [sim, float(np.sqrt(max(0.0, 1.0 - sim**2)))] + [0.0] * 6

        # Order matches self.paper_chunks: [abstract, intro, method, results, conclusion, references]
        mock_doc_vectors = [
            make_vec(0.2013),  # Abstract
            make_vec(0.2658),  # Intro
            make_vec(0.1945),  # Method
            make_vec(0.1800),  # Results
            make_vec(0.1969),  # Conclusion
            make_vec(0.2113),  # References
        ]
        # Query unit vector along dim 0
        self.mock_embedding_service.embed_query.return_value = [1.0] + [0.0] * 7

        passages = self.retriever.retrieve(
            query="what is this research paper about?",
            chunks=self.paper_chunks,
            vectors=mock_doc_vectors,
            top_k=6,
            source_identifier=self.doc_id,
        )

        # Verify ordering: Intro (#1) -> Abstract (#2) -> Conclusion (#3) -> Method (#4) -> Results (#5) -> References (#6)
        ranked_ids = [p.chunk_id for p in passages]
        self.assertEqual(passages[0].chunk_id, "chunk_002_intro")
        self.assertEqual(passages[1].chunk_id, "chunk_001_abstract")
        self.assertEqual(passages[2].chunk_id, "chunk_005_conclusion")

        # Abstract must strictly outrank References
        abstract_rank = ranked_ids.index("chunk_001_abstract")
        ref_rank = ranked_ids.index("chunk_006_references")
        self.assertLess(abstract_rank, ref_rank, "Abstract must outrank References for overview query")

        # Check raw vs ranking scores on abstract:
        # raw = 0.2013, boost = +0.03 -> ranking_score = 0.2313
        abstract_p = next(p for p in passages if p.chunk_id == "chunk_001_abstract")
        self.assertAlmostEqual(abstract_p.raw_similarity, 0.2013, places=3)
        self.assertAlmostEqual(abstract_p.similarity_score, 0.2313, places=3)
        self.assertEqual(abstract_p.section_type, SectionType.ABSTRACT.value)
        self.assertEqual(abstract_p.query_intent, QueryIntent.OVERVIEW.value)

        # Check references score: raw = 0.2113, penalty = -0.05 -> ranking_score = 0.1613
        ref_p = next(p for p in passages if p.chunk_id == "chunk_006_references")
        self.assertAlmostEqual(ref_p.raw_similarity, 0.2113, places=3)
        self.assertAlmostEqual(ref_p.similarity_score, 0.1613, places=3)
        self.assertEqual(ref_p.section_type, SectionType.REFERENCES.value)

    def test_citation_query_does_not_penalize_references(self) -> None:
        """For citation queries, references must NOT be penalized and should rank top."""
        def make_vec(sim: float) -> list[float]:
            return [sim, float(np.sqrt(max(0.0, 1.0 - sim**2)))] + [0.0] * 6

        mock_doc_vectors = [
            make_vec(0.18),  # Abstract
            make_vec(0.19),  # Intro
            make_vec(0.15),  # Method
            make_vec(0.14),  # Results
            make_vec(0.16),  # Conclusion
            make_vec(0.35),  # References has strong citation match
        ]
        self.mock_embedding_service.embed_query.return_value = [1.0] + [0.0] * 7

        passages = self.retriever.retrieve(
            query="who wrote the MySQL Security Baseline paper cited in references?",
            chunks=self.paper_chunks,
            vectors=mock_doc_vectors,
            top_k=3,
        )

        self.assertEqual(passages[0].chunk_id, "chunk_006_references")
        # With citation boost (+0.04) and no penalty: 0.35 + 0.04 = 0.39
        self.assertAlmostEqual(passages[0].raw_similarity, 0.35, places=2)
        self.assertAlmostEqual(passages[0].similarity_score, 0.39, places=2)
        self.assertEqual(passages[0].query_intent, QueryIntent.CITATION.value)

    def test_methodology_query_favors_methodology(self) -> None:
        """Methodology queries favor methodology passages."""
        def make_vec(sim: float) -> list[float]:
            return [sim, float(np.sqrt(max(0.0, 1.0 - sim**2)))] + [0.0] * 6

        mock_doc_vectors = [
            make_vec(0.30),  # Abstract
            make_vec(0.31),  # Intro
            make_vec(0.30),  # Method (close to intro)
            make_vec(0.20),  # Results
            make_vec(0.20),  # Conclusion
            make_vec(0.15),  # References
        ]
        self.mock_embedding_service.embed_query.return_value = [1.0] + [0.0] * 7

        passages = self.retriever.retrieve(
            query="how does the proposed encryption algorithm work?",
            chunks=self.paper_chunks,
            vectors=mock_doc_vectors,
            top_k=3,
        )

        # Method raw 0.30 + 0.03 = 0.33, outranking Intro (0.31) and Abstract (0.30)
        self.assertEqual(passages[0].chunk_id, "chunk_003_method")
        self.assertAlmostEqual(passages[0].similarity_score, 0.33, places=2)
        self.assertEqual(passages[0].query_intent, QueryIntent.METHODOLOGY.value)

    def test_results_query_favors_results(self) -> None:
        """Results and benchmark queries favor results passages."""
        def make_vec(sim: float) -> list[float]:
            return [sim, float(np.sqrt(max(0.0, 1.0 - sim**2)))] + [0.0] * 6

        mock_doc_vectors = [
            make_vec(0.25),  # Abstract
            make_vec(0.24),  # Intro
            make_vec(0.26),  # Method
            make_vec(0.25),  # Results (close to method)
            make_vec(0.20),  # Conclusion
            make_vec(0.10),  # References
        ]
        self.mock_embedding_service.embed_query.return_value = [1.0] + [0.0] * 7

        passages = self.retriever.retrieve(
            query="what are the performance evaluation results and throughput?",
            chunks=self.paper_chunks,
            vectors=mock_doc_vectors,
            top_k=3,
        )

        # Results raw 0.25 + 0.03 = 0.28, outranking Method (0.26)
        self.assertEqual(passages[0].chunk_id, "chunk_004_results")
        self.assertAlmostEqual(passages[0].similarity_score, 0.28, places=2)
        self.assertEqual(passages[0].query_intent, QueryIntent.RESULTS.value)

    def test_genuine_semantic_relevance_dominates_section_bonus(self) -> None:
        """Section bonus (0.03) must NOT allow an irrelevant passage to outrank genuinely relevant evidence."""
        def make_vec(sim: float) -> list[float]:
            return [sim, float(np.sqrt(max(0.0, 1.0 - sim**2)))] + [0.0] * 6

        # Abstract has very low relevance (0.10); Method has high relevance (0.60)
        mock_doc_vectors = [
            make_vec(0.10),  # Abstract
            make_vec(0.15),  # Intro
            make_vec(0.60),  # Method
            make_vec(0.15),  # Results
            make_vec(0.10),  # Conclusion
            make_vec(0.05),  # References
        ]
        self.mock_embedding_service.embed_query.return_value = [1.0] + [0.0] * 7

        passages = self.retriever.retrieve(
            query="what is this research paper about?",
            chunks=self.paper_chunks,
            vectors=mock_doc_vectors,
            top_k=2,
        )

        # Even with Abstract overview bonus (+0.03 -> 0.13), Method at 0.60 overwhelmingly wins!
        self.assertEqual(passages[0].chunk_id, "chunk_003_method")
        self.assertAlmostEqual(passages[0].similarity_score, 0.60, places=2)

    def test_missing_section_metadata_does_not_crash(self) -> None:
        """When section metadata is absent (None or empty), retrieval still functions safely."""
        chunks_no_headers = [
            TextChunk(
                chunk_id="chunk_no_sec_1",
                document_id="doc.pdf",
                text="Some technical content about symmetric ciphers.",
                page_no=1,
                section_heading=None,
            ),
            TextChunk(
                chunk_id="chunk_no_sec_2",
                document_id="doc.pdf",
                text="Further discussion on database tables.",
                page_no=2,
                section_heading=None,
            ),
        ]
        vectors = [
            [0.8, 0.6, 0.0, 0.0],
            [0.6, 0.8, 0.0, 0.0],
        ]
        self.mock_embedding_service.embed_query.return_value = [1.0, 0.0, 0.0, 0.0]

        passages = self.retriever.retrieve(
            query="symmetric ciphers",
            chunks=chunks_no_headers,
            vectors=vectors,
            top_k=2,
        )

        self.assertEqual(len(passages), 2)
        self.assertEqual(passages[0].chunk_id, "chunk_no_sec_1")
        # Cosine similarity is 0.8 / 1.0 = 0.8
        self.assertAlmostEqual(passages[0].similarity_score, 0.8, places=3)
        self.assertAlmostEqual(passages[0].raw_similarity, 0.8, places=3)
        self.assertEqual(passages[0].section_type, SectionType.OTHER.value)

    def test_configurable_ranking_can_be_disabled(self) -> None:
        """When ranking adjustment is disabled via config, raw cosine similarity is restored."""
        def make_vec(sim: float) -> list[float]:
            return [sim, float(np.sqrt(max(0.0, 1.0 - sim**2)))] + [0.0] * 6

        # In this vector setup, References (0.2113) has higher raw sim than Abstract (0.2013)
        mock_doc_vectors = [
            make_vec(0.2013),  # Abstract
            make_vec(0.2658),  # Intro
            make_vec(0.1945),  # Method
            make_vec(0.1800),  # Results
            make_vec(0.1969),  # Conclusion
            make_vec(0.2113),  # References
        ]
        self.mock_embedding_service.embed_query.return_value = [1.0] + [0.0] * 7

        cfg_disabled = RankingConfig(enabled=False)
        passages = self.retriever.retrieve(
            query="what is this research paper about?",
            chunks=self.paper_chunks,
            vectors=mock_doc_vectors,
            top_k=3,
            ranking_config=cfg_disabled,
        )

        # Without section-aware adjustments, References (0.2113) outranks Abstract (0.2013)
        self.assertEqual(passages[0].chunk_id, "chunk_002_intro")
        self.assertEqual(passages[1].chunk_id, "chunk_006_references")
        self.assertEqual(passages[2].chunk_id, "chunk_001_abstract")
        self.assertAlmostEqual(passages[1].similarity_score, 0.2113, places=3)
        self.assertAlmostEqual(passages[2].similarity_score, 0.2013, places=3)

    def test_provenance_and_metadata_preserved(self) -> None:
        """Retrieved passages preserve original text, page numbers, and provenance completely."""
        self.mock_embedding_service.embed_query.return_value = [1.0] + [0.0] * 7
        doc_vectors = [[1.0] + [0.0] * 7] * len(self.paper_chunks)

        passages = self.retriever.retrieve(
            query="test",
            chunks=self.paper_chunks,
            vectors=doc_vectors,
            top_k=1,
            source_identifier="custom_doc.pdf",
        )

        p = passages[0]
        self.assertEqual(p.source_identifier, "custom_doc.pdf")
        self.assertIsNotNone(p.page_no)
        self.assertTrue(len(p.page_numbers) > 0)
        self.assertTrue(len(p.text) > 20)
        self.assertIn("chunk_", p.chunk_id)


if __name__ == "__main__":
    unittest.main()
