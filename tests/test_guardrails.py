"""Offline normal/failure coverage for Phase 1 acceptance boundaries."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

import httpx
from docling.datamodel.base_models import ConversionStatus
from docling.exceptions import ConversionError
from docling_core.types.doc import DoclingDocument, DocItemLabel, ProvenanceItem, BoundingBox, Size

from src.embeddings import JinaEmbeddingService, RateLimitConfig, reset_global_rate_limiter
from src.generation import GenerationService, GenerationValidationError, extract_citations
from src.models import (DocumentElement, DocumentMetadata, ElementType, GeneratedAnswer,
                        GroundedCitation, PageInfo, ParsedDocument, RetrievedPassage, TextChunk)
from src.parser import DoclingParser
from src.retrieval import SemanticRetrievalService
from src.storage import LocalVectorStore
from src.validation import validate_extraction


def document(text: str = "The experiment measured 90 percent accuracy.") -> ParsedDocument:
    return ParsedDocument(
        metadata=DocumentMetadata(filename="paper.pdf", file_size_bytes=100, num_pages=1),
        pages={1: PageInfo(page_no=1)},
        elements=[DocumentElement(id="e1", element_type=ElementType.PARAGRAPH, raw_label="text", text=text, page_no=1)],
        full_markdown=text,
    )


def evidence() -> RetrievedPassage:
    return RetrievedPassage(chunk_id="c1", document_id="paper.pdf", text="Measured accuracy was 90 percent.",
                            similarity_score=0.9, page_no=1, page_numbers=[1], section_heading="Results")


def completion(content: object = "Measured accuracy was 90 percent [1].", finish: object = "stop") -> NS:
    return NS(choices=[NS(message=NS(content=content, tool_calls=None, function_call=None), finish_reason=finish)], usage=None)


class TestExtractionAcceptance(unittest.TestCase):
    def converted(self, text: str = "Scientific result", pages: int = 1, status: ConversionStatus = ConversionStatus.SUCCESS) -> NS:
        doc = DoclingDocument(name="paper")
        for p in range(1, pages + 1):
            doc.add_page(page_no=p, size=Size(width=612, height=792))
        if text:
            doc.add_text(label=DocItemLabel.TEXT, text=text, prov=ProvenanceItem(
                page_no=1, charspan=(0, len(text)), bbox=BoundingBox(l=10, t=50, r=200, b=10)))
        return NS(document=doc, input=NS(page_count=pages), status=status, errors=[])

    def parse(self, converted: NS):
        parser = DoclingParser()
        parser._converter = MagicMock()
        parser._converter.convert.return_value = converted
        return parser.parse(b"%PDF-1.4 controlled conversion fixture", "paper.pdf")

    def test_normal_docling_domain_conversion(self) -> None:
        result = self.parse(self.converted())
        self.assertTrue(result.success, result.error_message)
        self.assertEqual(result.document.metadata.status, "success")
        self.assertEqual(result.document.elements[0].page_no, 1)

    def test_empty_and_effectively_unusable_extraction(self) -> None:
        for text in ("", " \n\t", "...", "\x00"):
            with self.subTest(text=text):
                result = self.parse(self.converted(text))
                self.assertFalse(result.success)
                self.assertTrue(result.error_message)
                self.assertIsNotNone(result.document)

    def test_partial_failed_and_source_errors_preserve_diagnostics(self) -> None:
        for status in (ConversionStatus.PARTIAL_SUCCESS, ConversionStatus.FAILURE):
            with self.subTest(status=status):
                converted = self.converted(status=status)
                converted.errors = ["Page 2 layout conversion failed"]
                result = self.parse(converted)
                self.assertFalse(result.success)
                self.assertIn("Page 2", result.error_details)
                self.assertNotEqual(result.document.metadata.status, "success")

    def test_converter_failure_and_missing_output(self) -> None:
        parser = DoclingParser()
        parser._converter = MagicMock()
        parser._converter.convert.side_effect = ConversionError("Damaged input")
        result = parser.parse(b"%PDF-1.4 broken")
        self.assertFalse(result.success)
        self.assertIn("Damaged input", result.error_details)
        converted = self.converted()
        converted.document = None
        self.assertFalse(self.parse(converted).success)

    def test_page_coverage_and_source_count(self) -> None:
        for missing in (True, False):
            with self.subTest(missing=missing):
                converted = self.converted(pages=2)
                if missing:
                    del converted.document.pages[2]
                else:
                    converted.input.page_count = 3
                self.assertFalse(self.parse(converted).success)
        converted = self.converted()
        converted.input.page_count = None
        self.assertFalse(self.parse(converted).success)

    def test_sparse_equations_and_image_heavy_pages(self) -> None:
        converted = self.converted("E=mc²", pages=3)
        converted.document.add_picture(prov=ProvenanceItem(page_no=2, charspan=(0, 0), bbox=BoundingBox(l=0, t=50, r=50, b=0)))
        self.assertTrue(self.parse(converted).success)
        image_only = self.converted("", pages=1)
        image_only.document.add_picture(prov=ProvenanceItem(page_no=1, charspan=(0, 0), bbox=BoundingBox(l=0, t=50, r=50, b=0)))
        self.assertFalse(self.parse(image_only).success)

    def test_missing_provenance_is_not_invented_as_page_one(self) -> None:
        converted = self.converted("")
        converted.document.add_text(label=DocItemLabel.TEXT, text="Missing page attribution")
        result = self.parse(converted)
        self.assertFalse(result.success)
        self.assertIsNone(result.document.elements[0].page_no)

    def test_real_table_is_usable_but_placeholder_is_not(self) -> None:
        doc = document()
        el = doc.elements[0]
        el.element_type = ElementType.TABLE
        el.text = "Table"
        el.table_markdown = "| Trial | Result |\n|---|---|\n| A | 90% |"
        validate_extraction(doc)
        el.table_markdown = None
        with self.assertRaisesRegex(ValueError, "Table content"):
            validate_extraction(doc)

    def test_duplicate_and_out_of_range_element_provenance(self) -> None:
        doc = document()
        doc.elements.append(copy.deepcopy(doc.elements[0]))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate_extraction(doc)
        doc.elements.pop()
        doc.elements[0].page_no = 2
        with self.assertRaisesRegex(ValueError, "provenance"):
            validate_extraction(doc)


class TestEmbeddingAcceptance(unittest.TestCase):
    def setUp(self) -> None:
        reset_global_rate_limiter()
        self.http = MagicMock()
        self.http.post.return_value.status_code = 200
        self.service = JinaEmbeddingService(api_key="offline-test", http_client=self.http)
        self.service.rate_limiter = MagicMock()

    def rows(self):
        return {"data": [{"index": 0, "embedding": [0.1] * 1024}, {"index": 1, "embedding": [0.2] * 1024}]}

    def test_valid_vectors_and_provider_index_mapping(self) -> None:
        response = self.rows()
        response["data"].reverse()
        self.http.post.return_value.json.return_value = response
        result = self.service.embed_documents(["first", "second"])
        self.assertEqual(result, [[0.1] * 1024, [0.2] * 1024])

    def test_dimensions_nonfinite_and_nonnumeric(self) -> None:
        for vector in ([0.1] * 1023, [0.1] * 1025, [float("nan")] * 1024,
                       [0.0] * 1024, [1e39] * 1024, [1e-50] * 1024,
                       [float("inf")] * 1024, [float("-inf")] * 1024,
                       [True] * 1024, ["0.1"] * 1024, None):
            with self.subTest(vector_type=type(vector)):
                response = self.rows()
                response["data"][0]["embedding"] = vector
                self.http.post.return_value.json.return_value = response
                with self.assertRaises(RuntimeError):
                    self.service.embed_queries(["first", "second"])
                self.assertEqual(self.service._query_cache, {})

    def test_missing_duplicate_and_invalid_indices(self) -> None:
        for index in (None, 0, -1, 2, True, "1", 1.0):
            with self.subTest(index=index):
                response = self.rows()
                response["data"][1]["index"] = index
                self.http.post.return_value.json.return_value = response
                with self.assertRaises(RuntimeError):
                    self.service.embed_documents(["first", "second"])
        response = self.rows()
        del response["data"][1]["index"]
        self.http.post.return_value.json.return_value = response
        with self.assertRaises(RuntimeError):
            self.service.embed_documents(["first", "second"])

    def test_malformed_missing_and_extra_responses(self) -> None:
        for response in (None, [], {}, {"data": {}}, {"data": [None, None]}, {"data": []},
                         {"data": self.rows()["data"][:1]}, {"data": self.rows()["data"] * 2},
                         {"error": "provider error", **self.rows()}):
            with self.subTest(response=response):
                self.http.post.return_value.json.return_value = response
                with self.assertRaises(RuntimeError):
                    self.service.embed_documents(["first", "second"])
        self.http.post.return_value.json.side_effect = ValueError("Invalid JSON")
        with self.assertRaises(RuntimeError):
            self.service.embed_query("first")

    def test_oversized_input_rejected_without_cardinality_change(self) -> None:
        self.service.rate_config = RateLimitConfig(max_batch_tokens=2)
        with self.assertRaisesRegex(ValueError, "cannot be split"):
            self.service.embed_query("oversized question " * 10)
        self.http.post.assert_not_called()

    def test_provider_authentication_and_timeout(self) -> None:
        self.http.post.return_value.status_code = 401
        with self.assertRaises(PermissionError):
            self.service.embed_query("first")
        self.http.post.side_effect = httpx.ReadTimeout("offline timeout")
        self.service.max_retries = 0
        with patch("src.embeddings.time.sleep"), self.assertRaises(TimeoutError):
            self.service.embed_query("first")


class TestCacheAcceptance(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = LocalVectorStore(self.temp.name)
        self.doc = document()
        self.embedding = MagicMock()
        self.embedding.get_model_name.return_value = "jina-embeddings-v5-text-small"
        self.embedding.get_output_dimension.return_value = 1024
        self.embedding.embed_documents.side_effect = lambda texts, **kwargs: [[0.1] * 1024 for t in texts]
        self.embedding.embed_query.return_value = [0.1] * 1024
        self.service = SemanticRetrievalService(self.embedding, self.store)
        self.chunks, self.vectors = self.service.index_document(self.doc)
        self.key = self.service.get_cache_key(self.doc)
        self.path = self.store._get_cache_path("paper.pdf", self.key)
        self.payload = json.loads(self.path.read_text())

    def mutate(self, transform, checksum=True):
        data = copy.deepcopy(self.payload)
        transform(data)
        if checksum:
            data["checksum"] = self.store._digest(data)
        self.path.write_text(json.dumps(data))

    def test_valid_cache_loading_and_fresh_retrieval(self) -> None:
        self.assertTrue(self.service.is_document_ready(self.doc))
        self.embedding.embed_documents.reset_mock()
        self.service.find_evidence("question one", self.doc, require_ready=True)
        self.service.find_evidence("question two", self.doc, require_ready=True)
        self.assertEqual(self.embedding.embed_query.call_count, 2)
        self.embedding.embed_documents.assert_not_called()

    def test_invalid_dimensions_counts_mapping_and_metadata(self) -> None:
        mutations = [lambda d: d["vectors"][0].pop(), lambda d: d["vectors"].clear(),
                     lambda d: d.update(count=2), lambda d: d["mapping"].clear(),
                     lambda d: d["mapping"][0].update(index=5), lambda d: d["mapping"].append(d["mapping"][0]),
                     lambda d: d["chunks"].append(d["chunks"][0]),
                     lambda d: d["chunks"][0].update(document_id="other.pdf"),
                     lambda d: d["metadata"].update(model="other-model"),
                     lambda d: d["metadata"].update(dimension=2), lambda d: d["metadata"].pop("content_hash"),
                     lambda d: d.update(doc_id="other.pdf"), lambda d: d["chunks"][0].pop("page_numbers")]
        for mutation in mutations:
            with self.subTest(mutation=mutation):
                self.mutate(mutation)
                self.assertIsNone(self.store.load("paper.pdf", self.key))
                self.assertFalse(self.service.is_document_ready(self.doc))

    def test_nonfinite_save_is_rejected_before_replacement(self) -> None:
        old = self.path.read_bytes()
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.store.save("paper.pdf", self.key, self.chunks, [[value] * 1024], self.service._index_metadata(self.doc))
            self.assertEqual(self.path.read_bytes(), old)

    def test_provenance_and_content_mismatch_cannot_be_ready(self) -> None:
        for field, value in (("page_no", 2), ("section_heading", "Invented"), ("text", "Fabricated content"), ("element_ids", ["outside-doc"])):
            with self.subTest(field=field):
                self.mutate(lambda d: d["chunks"][0].update({field: value}))
                self.assertFalse(self.service.is_document_ready(self.doc))
        self.doc.elements[0].page_no = 2
        self.assertNotEqual(self.key, self.service.get_cache_key(self.doc))

    def test_checksum_corruption_incomplete_json_and_rebuild(self) -> None:
        self.mutate(lambda d: d["vectors"][0].__setitem__(0, 0.5), checksum=False)
        self.assertIsNone(self.store.load("paper.pdf", self.key))
        self.path.write_text('{"version":')
        self.assertFalse(self.service.is_document_ready(self.doc))
        with self.assertRaises(RuntimeError):
            self.service.find_evidence("question", self.doc, require_ready=True)
        self.embedding.embed_documents.reset_mock()
        self.service.index_document(self.doc)
        self.assertTrue(self.service.is_document_ready(self.doc))
        self.embedding.embed_documents.assert_called_once()

    def test_atomic_replace_and_serialization_failures_preserve_previous_cache(self) -> None:
        meta = self.service._index_metadata(self.doc)
        self.store.save_partial("paper.pdf", self.key, self.chunks, self.vectors, meta)
        partial = self.store._get_partial_cache_path("paper.pdf", self.key)
        for save, path in ((self.store.save, self.path), (self.store.save_partial, partial)):
            old = path.read_bytes()
            for failure in ("replace", "dump", "fsync"):
                target = {"replace": "pathlib.Path.replace", "dump": "src.storage.json.dump", "fsync": "src.storage.os.fsync"}[failure]
                with self.subTest(failure=failure, partial=path == partial), patch(target, side_effect=OSError("Simulated interrupted persistence")), self.assertRaises(OSError):
                    save("paper.pdf", self.key, self.chunks, self.vectors, meta)
                self.assertEqual(path.read_bytes(), old)
                self.assertEqual(sorted(p.name for p in Path(self.temp.name).iterdir()), sorted([self.path.name, partial.name]))

    def test_invalid_partial_cache_is_rebuilt_without_resuming(self) -> None:
        meta = self.service._index_metadata(self.doc)
        bad_chunks = copy.deepcopy(self.chunks)
        bad_chunks[0].text = "Incorrect prefix content"
        self.store.save_partial("paper.pdf", self.key, bad_chunks, self.vectors, meta)
        self.path.unlink()
        self.embedding.embed_documents.reset_mock()
        chunks, _ = self.service.index_document(self.doc)
        self.assertEqual(chunks[0].text, self.chunks[0].text)
        self.embedding.embed_documents.assert_called_once()
        self.assertIsNone(self.store.load_partial("paper.pdf", self.key))


class TestCitationAndGenerationAcceptance(unittest.TestCase):
    def setUp(self) -> None:
        self.client = MagicMock()
        self.client.chat.completions.create.return_value = completion()
        self.usage = MagicMock()
        self.service = GenerationService(client=self.client, usage_store=self.usage)
        self.passages = [evidence()]

    def test_valid_completed_response_and_repeated_citations(self) -> None:
        self.client.chat.completions.create.return_value = completion("Measured accuracy [1]. Repeated observation [1].")
        result = self.service.generate_answer("What accuracy?", self.passages)
        self.assertEqual(len(result.citations), 1)
        self.assertEqual(result.to_dict()["citations"][0]["passage"], result.to_dict()["retrieved_passages"][0])
        self.client.chat.completions.create.assert_called_once()
        self.usage.record_success.assert_called_once()

    def test_unknown_duplicate_and_malformed_citation_tokens(self) -> None:
        for token in ("[0]", "[2]", "[1,1]", "[1-2]", "[Evidence nope]", "[1,]", "[1;2]", "[1", "[Evidence 1"):
            with self.subTest(token=token):
                self.client.chat.completions.create.return_value = completion("Accuracy " + token)
                with self.assertRaises(GenerationValidationError):
                    self.service.generate_answer("Question", self.passages)
        self.usage.record_success.assert_not_called()

    def test_citation_chunk_page_and_section_mismatch(self) -> None:
        citation = GroundedCitation(citation_id=1, passage=evidence())
        for field, value in (("chunk_id", "other"), ("page_numbers", [2]), ("section_heading", "Methods")):
            with self.subTest(field=field):
                broken = copy.deepcopy(citation)
                setattr(broken, field, value)
                with self.assertRaises(ValueError):
                    broken.to_dict()

    def test_citation_outside_current_retrieval_and_duplicate_id(self) -> None:
        foreign = evidence()
        foreign.document_id = "other.pdf"
        for citations in ([GroundedCitation(1, foreign)], [GroundedCitation(1, evidence()), GroundedCitation(1, evidence())]):
            with self.subTest(citations=citations), self.assertRaises(ValueError):
                GeneratedAnswer(question="Q", answer_text="A [1]", citations=citations, retrieved_passages=self.passages).to_dict()

    def test_serialized_citation_roundtrip_rejects_missing_or_invalid_metadata(self) -> None:
        data = GroundedCitation(1, evidence()).to_dict()
        self.assertEqual(GroundedCitation.from_dict(data).to_dict(), data)
        for field, value in (("citation_id", "1"), ("page_numbers", []), ("chunk_id", ""), ("section_heading", None)):
            with self.subTest(field=field):
                bad = {**data, field: value}
                with self.assertRaises(ValueError):
                    GroundedCitation.from_dict(bad)
        del data["chunk_id"]
        with self.assertRaises(ValueError):
            GroundedCitation.from_dict(data)

    def test_wrong_document_chunk_text_page_and_section_in_retrieval(self) -> None:
        retrieval = MagicMock()
        retrieval.load_validated_index.return_value = ([TextChunk(chunk_id="c1", document_id="paper.pdf", text=evidence().text, page_no=1, page_numbers=[1], section_heading="Results")], [])
        for field, value in (("document_id", "other.pdf"), ("chunk_id", "outside-result"), ("text", "Different evidence"), ("page_no", 2), ("page_numbers", [2]), ("section_heading", "Other")):
            with self.subTest(field=field):
                bad = evidence()
                setattr(bad, field, value)
                retrieval.find_evidence.return_value = [bad]
                with self.assertRaises(GenerationValidationError):
                    self.service.ask_document("Question", document(), retrieval)
        self.client.chat.completions.create.assert_not_called()

    def test_empty_malformed_incomplete_and_truncated_completion(self) -> None:
        cases = [None, NS(), NS(choices=[]), NS(choices={}), NS(choices=[None]),
                 completion(""), completion(" \n"), completion(None), completion([]),
                 completion("..."), completion("answer", "length"), completion("answer", None),
                 completion("answer", "tool_calls"), completion("answer", "content_filter")]
        for response in cases:
            with self.subTest(response=response):
                self.client.chat.completions.create.return_value = response
                with self.assertRaises(GenerationValidationError):
                    self.service.generate_answer("Question", self.passages)
        self.usage.record_success.assert_not_called()
        self.assertEqual(self.usage.record_failure.call_count, len(cases))

    def test_invalid_completion_usage(self) -> None:
        for usage in (NS(prompt_tokens=-1, completion_tokens=2, total_tokens=1), NS(prompt_tokens=1, completion_tokens="2", total_tokens=3), NS(prompt_tokens=1, completion_tokens=2, total_tokens=4)):
            with self.subTest(usage=usage):
                response = completion()
                response.usage = usage
                self.client.chat.completions.create.return_value = response
                with self.assertRaises(GenerationValidationError):
                    self.service.generate_answer("Question", self.passages)

    def test_formatting_preserves_valid_scientific_text_and_citations(self) -> None:
        self.client.chat.completions.create.return_value = completion("### Result\n**Accuracy** was 90% [1]. Vector [x, y] and x_1 remain valid.")
        result = self.service.generate_answer("Question", self.passages)
        self.assertIn("[1]", result.answer_text)
        self.assertIn("[x, y]", result.answer_text)
        self.assertIn("x_1", result.answer_text)


if __name__ == "__main__":
    unittest.main()
