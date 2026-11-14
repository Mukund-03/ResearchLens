"""RRF, retrieval integration, explicit degradation and unchanged grounding checks."""
from __future__ import annotations

from dataclasses import replace
import json
import unittest
from unittest.mock import MagicMock, patch

from src.bm25 import BM25Index, BM25OperationalError
from src.embeddings import EmbeddingService
from src.evidence import plan_evidence, usable_for_synthesis
from src.generation import extract_citations, validate_evidence
from src.hybrid_retrieval import HybridConfig, HybridRetriever, reciprocal_rank_fusion
from src.models import RetrievedPassage, TextChunk
from src.provider_policy import ProviderError, ProviderTimeout, operation_budget
from src.retrieval import SemanticRetriever, SemanticRetrievalService
from tests.test_api import BaseAPITestCase


def chunk(identity: str, text: str, **kwargs: object) -> TextChunk:
    return TextChunk(identity, "paper.pdf", text, page_no=1, page_numbers=[1], **kwargs)


def passage(identity: str, text: str | None = None) -> RetrievedPassage:
    return RetrievedPassage(identity, "paper.pdf", text or identity, .4, raw_similarity=.4,
                            page_no=1, page_numbers=[1], revision_id="revision-1", bm25_score=2)


class TestRRF(unittest.TestCase):
    def test_both_branches_and_one_branch(self) -> None:
        a, b, c = [passage(x) for x in ("a", "b", "c")]
        result = reciprocal_rank_fusion([a, b], [c, a], "revision-1", 20)
        scores = {p.chunk_id: p.rrf_score for p in result}
        self.assertAlmostEqual(scores["a"], 1/21 + 1/22)
        self.assertAlmostEqual(scores["b"], 1/22)
        self.assertAlmostEqual(scores["c"], 1/21)
        self.assertEqual(result[0].raw_similarity, .4)

    def test_ties_are_deterministic_and_k_is_configurable(self) -> None:
        a, b = passage("a"), passage("b")
        self.assertEqual([p.chunk_id for p in reciprocal_rank_fusion([b], [a], "revision-1")], ["a", "b"])
        for k in (10, 20, 60):
            self.assertAlmostEqual(reciprocal_rank_fusion([a], [a], "revision-1", k)[0].rrf_score, 2/(k+1))

    def test_identical_duplicate_identity_contributes_once_per_branch(self) -> None:
        a, b = passage("a"), passage("b")
        result = reciprocal_rank_fusion([a, a, b], [], "revision-1")
        self.assertEqual([p.rrf_score for p in result], [1/21, 1/22])

    def test_conflicting_content_provenance_and_revision_rejected(self) -> None:
        a = passage("a")
        for wrong in (replace(a, text="conflict"), replace(a, page_no=2),
                      replace(a, revision_id="revision-2"), replace(a, document_id="other"),
                      replace(a, metadata={"quarantined": True}), replace(a, raw_similarity=-.4)):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                reciprocal_rank_fusion([a], [wrong], "revision-1")

    def test_invalid_identity_and_candidate_bounds(self) -> None:
        for candidate in (replace(passage("a"), chunk_id=""), replace(passage("a"), chunk_id=" "),
                          replace(passage("a"), revision_id=None), replace(passage("a"), bm25_score=float("nan"))):
            with self.assertRaises(ValueError):
                reciprocal_rank_fusion([candidate], [], "revision-1")
        with self.assertRaises(ValueError):
            reciprocal_rank_fusion([passage(str(i)) for i in range(41)], [], "revision-1")
        with self.assertRaises(ValueError):
            reciprocal_rank_fusion([], [], "revision-1", 0)
        union = reciprocal_rank_fusion([passage(f"d{i}") for i in range(40)],
                                       [passage(f"s{i}") for i in range(40)], "revision-1")
        self.assertEqual(len(union), 80)


class TestHybridRetrieval(unittest.TestCase):
    def setUp(self) -> None:
        self.embedding = MagicMock(spec=EmbeddingService)
        self.embedding.embed_query.return_value = [1., 0.]
        self.embedding.embed_queries.side_effect = lambda queries: [[1., 0.] for _ in queries]
        self.retriever = HybridRetriever(self.embedding, revision_id="revision-1")
        self.chunks = [chunk("c1", "AES-256 authenticated encryption"), chunk("c2", "network security")]
        self.vectors = [[1., 0.], [.5, .5]]

    def test_success_scores_and_provenance_are_separate(self) -> None:
        result = self.retriever.retrieve_with_diagnostics("AES-256", self.chunks, self.vectors)
        self.assertEqual(result.diagnostics["mode"], "hybrid")
        self.assertFalse(result.diagnostics["degraded"])
        first = result.passages[0]
        self.assertEqual(first.raw_similarity, 1)
        self.assertGreater(first.bm25_score, 0)
        self.assertEqual(first.rrf_score, first.ranking_score)
        self.assertEqual(first.revision_id, "revision-1")
        validate_evidence(result.passages, self.chunks)
        citations, invalid = extract_citations("AES-256 is used [1].", result.passages)
        self.assertFalse(invalid)
        self.assertEqual(citations[0].passage.to_dict(), first.to_dict())
        self.assertNotIn("AES-256", json.dumps(result.diagnostics))

    def test_sparse_only_candidate_retains_its_actual_negative_cosine(self) -> None:
        chunks = [chunk(f"c{i:02}", "ordinary text") for i in range(45)] + [chunk("target", "DS18B20")]
        vectors = [[1., 0.]] * 45 + [[-1., 0.]]
        result = self.retriever.retrieve_with_diagnostics("DS18B20", chunks, vectors, 20)
        candidate = next(p for p in result.passages if p.chunk_id == "target")
        self.assertGreater(candidate.rrf_score, 0)
        self.assertGreater(candidate.bm25_score, 0)
        self.assertEqual(candidate.raw_similarity, -1)
        self.assertFalse(usable_for_synthesis(candidate))
        self.assertNotIn("target", [p.chunk_id for p in plan_evidence("DS18B20", [result.passages], 20).passages])

    def test_quarantine_gate_and_exact_content_deduplication(self) -> None:
        chunks = [chunk("a", "AES-256", metadata={"quarantined": True}), chunk("b", "AES-256", metadata={"quarantined": True})]
        result = self.retriever.retrieve_with_diagnostics("AES-256", chunks, [[1, 0], [1, 0]])
        self.assertEqual(len(result.passages), 1)
        self.assertFalse(usable_for_synthesis(result.passages[0]))

    def test_recoverable_build_and_scoring_failures_fall_back_to_exact_dense_behavior(self) -> None:
        expected = SemanticRetriever(self.embedding).retrieve("AES-256", self.chunks, self.vectors)
        for failure in (BM25OperationalError(), MemoryError()):
            with patch("src.hybrid_retrieval.BM25Index", side_effect=failure):
                result = self.retriever.retrieve_with_diagnostics("AES-256", self.chunks, self.vectors)
            self.assertEqual(result.diagnostics["mode"], "dense_fallback")
            self.assertTrue(result.diagnostics["degraded"])
            self.assertEqual([(p.chunk_id, p.raw_similarity, p.ranking_score) for p in result.passages],
                             [(p.chunk_id, p.raw_similarity, p.ranking_score) for p in expected])
            self.assertTrue(all(p.rrf_score is None for p in result.passages))
        with patch.object(BM25Index, "scores", side_effect=BM25OperationalError("resource_unavailable")):
            result = self.retriever.retrieve_with_diagnostics("AES-256", self.chunks, self.vectors)
        self.assertEqual(result.diagnostics["failure_category"], "resource_unavailable")

    def test_integrity_errors_never_fall_back(self) -> None:
        for broken in ([self.chunks[0], replace(self.chunks[0], text="conflict")],
                       [self.chunks[0], replace(self.chunks[1], document_id="other")]):
            with patch("src.hybrid_retrieval.BM25Index") as build, self.assertRaises(ValueError):
                self.retriever.retrieve("AES-256", broken, self.vectors)
            build.assert_not_called()
        with patch("src.hybrid_retrieval.BM25Index", side_effect=ValueError("invalid corpus")), self.assertRaises(ValueError):
            self.retriever.retrieve("AES-256", self.chunks, self.vectors)

    def test_dense_embedding_or_ranking_failure_is_fatal(self) -> None:
        with patch.object(self.embedding, "embed_query", side_effect=ProviderError("invalid_response")), self.assertRaises(ProviderError):
            self.retriever.retrieve("AES-256", self.chunks, self.vectors)
        with patch("src.hybrid_retrieval.BM25Index") as build, self.assertRaises(ValueError):
            self.retriever.retrieve("AES-256", self.chunks, [[float("nan"), 0], [1, 0]])
        build.assert_not_called()
        with patch.object(self.embedding, "embed_query", return_value=[0., 0.]), self.assertRaises(ValueError):
            self.retriever.retrieve("AES-256", self.chunks, self.vectors)

    def test_deadline_exceeded_never_returns_dense_fallback(self) -> None:
        with operation_budget(.01) as budget:
            budget.deadline = 0
            with self.assertRaises(ProviderTimeout):
                self.retriever.retrieve("AES-256", self.chunks, self.vectors)
        with patch.object(BM25Index, "scores", side_effect=ProviderTimeout("deadline_exceeded")), self.assertRaises(ProviderTimeout):
            self.retriever.retrieve("AES-256", self.chunks, self.vectors)

    def test_multipart_builds_once_and_propagates_degraded_diagnostics(self) -> None:
        service = SemanticRetrievalService(self.embedding)
        doc = MagicMock()
        doc.metadata.filename = "paper.pdf"
        service.load_validated_index = MagicMock(return_value=(self.chunks, self.vectors))
        with patch("src.hybrid_retrieval.BM25Index", wraps=BM25Index) as build:
            plan = service.select_evidence("AES-256?; Network security?", doc)
        self.assertEqual(build.call_count, 1)
        self.embedding.embed_queries.assert_called_once()
        self.assertEqual(len(plan.retrieval_diagnostics["parts"]), 2)
        with patch("src.hybrid_retrieval.BM25Index", side_effect=BM25OperationalError()):
            plan = service.select_evidence("AES-256?; Network security?", doc)
        self.assertTrue(plan.diagnostics()["retrieval"]["degraded"])

    def test_one_sparse_part_failure_falls_back_for_the_entire_batch(self) -> None:
        score = BM25Index([c.text for c in self.chunks]).scores("AES-256")
        with patch.object(BM25Index, "scores", side_effect=[score, BM25OperationalError()]):
            results = self.retriever.retrieve_batch_with_diagnostics(["AES-256", "network"], self.chunks, self.vectors)
        self.assertTrue(all(r.diagnostics["mode"] == "dense_fallback" for r in results))
        self.assertTrue(all(p.rrf_score is None for r in results for p in r.passages))

    def test_corpus_and_final_count_admission_limits(self) -> None:
        for k in (0, 21):
            with self.assertRaises(ValueError):
                self.retriever.retrieve("AES-256", self.chunks, self.vectors, k)
        limited = HybridRetriever(self.embedding, config=HybridConfig(max_chunks=1))
        with self.assertRaises(ValueError):
            limited.retrieve("AES-256", self.chunks, self.vectors)

    def test_missing_revision_index_fails_before_any_sparse_work(self) -> None:
        service = SemanticRetrievalService(self.embedding)
        service.load_validated_index = MagicMock(return_value=None)
        doc = MagicMock()
        with patch("src.hybrid_retrieval.BM25Index") as build, self.assertRaises(RuntimeError):
            service.find_evidence("AES-256", doc, require_ready=True)
        build.assert_not_called()
        self.embedding.embed_query.assert_not_called()

    def test_batch_and_single_share_results_and_no_lexical_hit_is_healthy(self) -> None:
        one = self.retriever.retrieve_with_diagnostics("missing", self.chunks, self.vectors, 2)
        batch = self.retriever.retrieve_batch_with_diagnostics(["missing"], self.chunks, self.vectors, 2)[0]
        self.assertEqual([p.to_dict() for p in one.passages], [p.to_dict() for p in batch.passages])
        self.assertEqual(one.diagnostics["bm25_candidate_count"], 0)
        self.assertFalse(one.diagnostics["degraded"])
        self.assertEqual(self.retriever.retrieve("", self.chunks, self.vectors), [])


class TestHybridAPI(BaseAPITestCase):
    def test_search_and_synthesis_explicitly_propagate_fallback(self) -> None:
        document_id, _ = self.create_ready_document()
        with patch("src.hybrid_retrieval.BM25Index", side_effect=BM25OperationalError()):
            response = self.client.post(f"/api/retrieval/{document_id}/search", json={"query": "AES-256"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["retrieval_diagnostics"]["mode"], "dense_fallback")
            response = self.client.post(f"/api/generation/{document_id}/synthesis", json={"question": "AES-256"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["evidence_diagnostics"]["retrieval"]["degraded"])

    def test_draft_evaluation_uses_shared_hybrid_retrieval(self) -> None:
        document_id, _ = self.create_ready_document()
        self.mock_embedding_service.embed_queries.side_effect = lambda queries: [
            self.mock_embedding_service.embed_query(q) for q in queries]
        with patch("src.hybrid_retrieval.BM25Index", wraps=BM25Index) as build:
            response = self.client.post(f"/api/evaluation/draft-dataset/{document_id}", json={"max_cases": 5})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(build.call_count, 1)
        self.assertTrue(all(d["mode"] == "hybrid" for d in response.json()["retrieval_diagnostics"]))


if __name__ == "__main__":
    unittest.main()
