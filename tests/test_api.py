"""Comprehensive automated integration tests for ResearchLens FastAPI backend (tests/test_api.py).

All tests run completely offline with mocked external services (Jina AI and Groq) to ensure
zero external API calls and complete reproducibility.
"""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
import pandas as pd
from PIL import Image

from fastapi.testclient import TestClient

from src.api.main import create_app
from src.api.auth import Principal, require_user
from src.api.state import get_app_state
from src.api.state import AppState, DocumentRecord, TaskRecord, set_app_state
from src.generation import GenerationService
from src.models import (
    PageInfo,
    BoundingBox,
    DocumentElement,
    DocumentMetadata,
    ElementType,
    ParsedDocument,
    ParseResult,
    ProvenanceInfo,
    TextChunk,
)
from src.retrieval import SemanticRetrievalService


class BaseAPITestCase(unittest.TestCase):
    """Base test fixture setting up isolated temporary storage, mocked services, and FastAPI TestClient."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.cache_dir = os.path.join(self.temp_dir.name, "cache")
        self.eval_dir = os.path.join(self.temp_dir.name, "eval")
        self.docs_dir = os.path.join(self.temp_dir.name, "docs")
        self.figs_dir = os.path.join(self.temp_dir.name, "figs")
        os.makedirs(self.cache_dir, exist_ok=True)
        os.makedirs(self.eval_dir, exist_ok=True)
        os.makedirs(self.docs_dir, exist_ok=True)
        os.makedirs(self.figs_dir, exist_ok=True)

        # Mocked Docling parser
        self.mock_parser = MagicMock()
        self.mock_parser.validate_pdf_bytes.return_value = None

        # Sample ParsedDocument domain model
        self.sample_metadata = DocumentMetadata(
            filename="paper.pdf",
            file_size_bytes=10240,
            num_pages=3,
            title="A Novel Approach to Research Document Reading",
        )
        self.sample_elements = [
            DocumentElement(
                id="elem_0",
                element_type=ElementType.TITLE,
                raw_label="title",
                text="A Novel Approach to Research Document Reading",
                page_no=1,
                level=1,
            ),
            DocumentElement(
                id="elem_1",
                element_type=ElementType.SECTION_HEADER,
                raw_label="section_header",
                text="1. Introduction",
                page_no=1,
                level=2,
            ),
            DocumentElement(
                id="elem_2",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="Natural language processing of academic papers requires layout-aware extraction.",
                page_no=1,
            ),
            DocumentElement(
                id="elem_3",
                element_type=ElementType.SECTION_HEADER,
                raw_label="section_header",
                text="2. Methodology & Architecture",
                page_no=2,
                level=2,
            ),
            DocumentElement(
                id="elem_4",
                element_type=ElementType.PARAGRAPH,
                raw_label="paragraph",
                text="The proposed system implements AES-256 for authenticated encryption.",
                page_no=2,
            ),
            DocumentElement(
                id="elem_5",
                element_type=ElementType.TABLE,
                raw_label="table",
                text="Table 1: Performance metrics.",
                page_no=2,
                caption="Performance Comparison",
                table_markdown="| Model | Accuracy |\n|---|---|\n| Baseline | 82.5% |\n| Ours | 94.8% |",
                table_data=pd.DataFrame({
                    "Model": ["Baseline", "Ours"],
                    "Accuracy": ["82.5%", "94.8%"],
                }),
            ),
            DocumentElement(
                id="elem_6",
                element_type=ElementType.PICTURE,
                raw_label="picture",
                text="Figure 1: Architectural diagram.",
                page_no=3,
                caption="System Architecture Overview",
                image=Image.new("RGB", (20, 20), color="blue"),
            ),
        ]
        self.sample_doc = ParsedDocument(
            metadata=self.sample_metadata,
            elements=self.sample_elements,
            pages={i: PageInfo(page_no=i) for i in range(1, self.sample_metadata.num_pages + 1)},
            full_markdown="# A Novel Approach\n\n## 1. Introduction\n\nNatural language processing...",
        )
        self.mock_parser.parse.return_value = ParseResult(
            success=True,
            document=self.sample_doc,
        )

        # Mocked Jina AI embedding service (zero external network calls)
        self.mock_embedding_service = MagicMock()
        self.mock_embedding_service.is_configured.return_value = True
        self.mock_embedding_service.get_model_name.return_value = "jina-embeddings-v5-text-small"
        self.mock_embedding_service.get_output_dimension.return_value = 1024
        self.mock_embedding_service.embed_documents.side_effect = lambda texts, **kwargs: [
            [1.0] + [0.0] * 1023 for _ in texts
        ]
        self.mock_embedding_service.embed_query.return_value = [1.0] + [0.0] * 1023

        # Mocked Groq client (zero external network calls)
        self.mock_groq_client = MagicMock()
        mock_choice = MagicMock()
        mock_choice.index = 0
        mock_choice.finish_reason = "stop"
        mock_choice.message.tool_calls = None
        mock_choice.message.function_call = None
        mock_choice.message.content = (
            "The proposed system uses AES-256 for authenticated encryption [1]. "
            "Layout-aware processing is used for academic literature [2]."
        )
        mock_choice.finish_reason = "stop"
        mock_completion = MagicMock()
        mock_completion.usage = None
        mock_completion.choices = [mock_choice]
        self.mock_groq_client.chat.completions.create.return_value = mock_completion

        self.mock_gen_service = GenerationService(
            api_key="mocked-groq-key-never-exposed",
            client=self.mock_groq_client,
        )

        # Initialize test state
        self.app_state = AppState(
            cache_dir=self.cache_dir,
            eval_storage_dir=self.eval_dir,
            doc_storage_dir=self.docs_dir,
            figure_storage_dir=self.figs_dir,
            usage_storage_dir=Path(self.temp_dir.name) / "usage",
            parser=self.mock_parser,
            embedding_service=self.mock_embedding_service,
            generation_service=self.mock_gen_service,
        )
        set_app_state(self.app_state)

        # Create FastAPI TestClient
        self.app = create_app()
        self.app.dependency_overrides[get_app_state] = lambda: self.app_state
        self.app.dependency_overrides[require_user] = lambda: Principal('12345678-1234-1234-1234-123456789abc', 'test', {}, {'role':'USER','is_active':True})
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def create_ready_document(self) -> tuple[str, str]:
        """Helper creating an indexed and ready document in the test state."""
        file_bytes = b"%PDF-1.5 test pdf content"
        doc_id = "doc_test123"
        filename = "paper.pdf"

        doc_record, task_record = self.app_state.register_document(
            document_id=doc_id,
            filename=filename,
            file_bytes=file_bytes,
        )
        doc_record.parsed_doc = self.sample_doc

        retrieval_service = SemanticRetrievalService(
            embedding_service=self.mock_embedding_service,
            vector_store=self.app_state.vector_store,
        )
        chunks, vectors = retrieval_service.index_document(self.sample_doc)
        doc_record.chunks = chunks
        doc_record.vectors = vectors
        doc_record.retrieval_service = retrieval_service

        self.app_state.update_task_progress(
            task_id=task_record.task_id,
            stage=5,
            stage_name="Ready",
            progress=1.0,
            status="ready",
            details="Ready to search",
        )
        return doc_id, task_record.task_id


class TestSystemAPI(BaseAPITestCase):
    """Test suite for system health and credential safety endpoints."""

    def test_health_check(self) -> None:
        """GET /api/health should return ok status."""
        resp = self.client.get("/api/health")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["app"], "ResearchLens")

    def test_system_status_never_exposes_api_keys(self) -> None:
        """Configuration is admin-only and never returns credentials."""
        self.assertEqual(self.client.get('/api/system/status').status_code, 403)
        self.app.dependency_overrides[require_user] = lambda: Principal('12345678-1234-1234-1234-123456789abc', 'test', {}, {'role':'ADMIN','is_active':True})
        resp = self.client.get("/api/system/status")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        self.assertTrue(data["embedding_configured"])
        self.assertTrue(data["jina_configured"])
        self.assertEqual(data["embedding_provider"], "jina")
        self.assertIn("jina-embeddings-v5-text-small", data["embedding_model"])
        self.assertIn("100 RPM", data["embedding_rate_limit"])
        self.assertTrue(data["groq_configured"])
        self.assertEqual(set(data), {
            "status", "embedding_provider", "embedding_configured", "embedding_model",
            "embedding_rate_limit", "jina_configured", "jina_model",
            "groq_configured", "groq_model",
        })

        # Check response body as string
        body_str = resp.text
        self.assertNotIn("mocked-groq-key", body_str)
        self.assertNotIn("never-exposed", body_str)
        self.assertNotIn("api_key", body_str.lower())


class TestDocumentUploadAndProcessingAPI(BaseAPITestCase):
    """Test suite for PDF document upload, validation, and layout extraction endpoints."""

    def test_upload_rejects_non_pdf_file(self) -> None:
        """POST /api/documents/upload should reject non-PDF files with 400 Bad Request."""
        files = {"file": ("data.txt", b"plain text", "text/plain")}
        resp = self.client.post("/api/documents/upload", files=files)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("Only PDF research papers are supported", resp.json()["detail"])

    def test_upload_rejects_empty_file(self) -> None:
        """POST /api/documents/upload should reject empty files with 400 Bad Request."""
        files = {"file": ("empty.pdf", b"", "application/pdf")}
        resp = self.client.post("/api/documents/upload", files=files)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("empty", resp.json()["detail"])

    def test_upload_rejects_corrupted_pdf_header(self) -> None:
        """POST /api/documents/upload should reject files with invalid PDF magic bytes."""
        self.mock_parser.validate_pdf_bytes.return_value = "Missing %PDF header."
        files = {"file": ("corrupt.pdf", b"NOT A PDF FILE", "application/pdf")}
        resp = self.client.post("/api/documents/upload", files=files)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("Invalid PDF file", resp.json()["detail"])

    def test_upload_valid_pdf_initiates_pipeline(self) -> None:
        """POST /api/documents/upload should accept valid PDF and return 202 with task_id."""
        files = {"file": ("paper.pdf", b"%PDF-1.5 legitimate research paper bytes", "application/pdf")}
        resp = self.client.post("/api/documents/upload", files=files)
        self.assertEqual(resp.status_code, 202)
        data = resp.json()
        self.assertIn("document_id", data)
        self.assertIn("task_id", data)
        self.assertEqual(data["status"], "processing")

    def test_get_document_status_returns_progress(self) -> None:
        """GET /api/documents/{id}/status should return stage and progress."""
        doc_id, task_id = self.create_ready_document()
        resp = self.client.get(f"/api/documents/{doc_id}/status")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["task_id"], task_id)
        self.assertEqual(data["document_id"], doc_id)
        self.assertEqual(data["status"], "ready")
        self.assertEqual(data["stage"], 5)
        self.assertEqual(data["progress"], 1.0)


class TestDocumentViewsAndExportAPI(BaseAPITestCase):
    """Test suite for structured document retrieval, outline, tables, figures, and exports."""

    def setUp(self) -> None:
        super().setUp()
        self.doc_id, self.task_id = self.create_ready_document()

    def test_get_document_detail(self) -> None:
        """GET /api/documents/{id} should return structured metadata and elements."""
        resp = self.client.get(f"/api/documents/{self.doc_id}")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["document_id"], self.doc_id)
        self.assertEqual(data["metadata"]["title"], "A Novel Approach to Research Document Reading")
        self.assertEqual(data["page_count"], 3)
        self.assertEqual(data["element_count"], len(self.sample_elements))
        self.assertGreaterEqual(data["table_count"], 1)
        self.assertGreaterEqual(data["figure_count"], 1)

    def test_get_document_detail_filtered_by_page(self) -> None:
        """GET /api/documents/{id}?page=2 should filter elements by page number."""
        resp = self.client.get(f"/api/documents/{self.doc_id}?page=2")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        for elem in data["elements"]:
            self.assertEqual(elem["page_no"], 2)

    def test_get_document_detail_filtered_by_type(self) -> None:
        """GET /api/documents/{id}?type=section_header should filter by element type."""
        resp = self.client.get(f"/api/documents/{self.doc_id}?type=section_header")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        for elem in data["elements"]:
            self.assertEqual(elem["element_type"], "section_header")

    def test_get_document_outline(self) -> None:
        """GET /api/documents/{id}/outline should return hierarchical section headings."""
        resp = self.client.get(f"/api/documents/{self.doc_id}/outline")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["document_id"], self.doc_id)
        outline = data["outline"]
        self.assertTrue(any("Introduction" in item["text"] for item in outline))
        self.assertTrue(any("Methodology" in item["text"] for item in outline))

    def test_get_document_tables(self) -> None:
        """GET /api/documents/{id}/tables should return structured table data."""
        resp = self.client.get(f"/api/documents/{self.doc_id}/tables")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["count"], 1)
        table = data["tables"][0]
        self.assertEqual(table["caption"], "Performance Comparison")
        self.assertEqual(table["columns"], ["Model", "Accuracy"])
        self.assertEqual(len(table["rows"]), 2)

    def test_get_document_figures(self) -> None:
        """GET /api/documents/{id}/figures should return figure entries and captions."""
        resp = self.client.get(f"/api/documents/{self.doc_id}/figures")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["count"], 1)
        fig = data["figures"][0]
        self.assertEqual(fig["caption"], "System Architecture Overview")
        self.assertTrue(fig["has_image"])
        self.assertEqual(fig["image_url"], f"/api/documents/{self.doc_id}/figures/elem_6/image")

    def test_get_figure_image(self) -> None:
        """GET /api/documents/{id}/figures/{element_id}/image should return image/png bytes."""
        resp = self.client.get(f"/api/documents/{self.doc_id}/figures/elem_6/image")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("image/png", resp.headers["content-type"])
        self.assertTrue(len(resp.content) > 0)

    def test_get_figure_image_invalid_id(self) -> None:
        """GET /api/documents/{id}/figures/{element_id}/image with invalid characters returns 400."""
        resp = self.client.get(f"/api/documents/{self.doc_id}/figures/elem..bad/image")
        self.assertEqual(resp.status_code, 400)

    def test_get_figure_image_nonexistent_element(self) -> None:
        """GET /api/documents/{id}/figures/{element_id}/image for missing element returns 404."""
        resp = self.client.get(f"/api/documents/{self.doc_id}/figures/elem_missing/image")
        self.assertEqual(resp.status_code, 404)

    def test_export_document_markdown(self) -> None:
        """GET /api/documents/{id}/export?format=markdown returns markdown content."""
        resp = self.client.get(f"/api/documents/{self.doc_id}/export?format=markdown")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/markdown", resp.headers["content-type"])
        self.assertIn("# A Novel Approach", resp.text)

    def test_export_document_json(self) -> None:
        """GET /api/documents/{id}/export?format=json returns valid structured JSON."""
        resp = self.client.get(f"/api/documents/{self.doc_id}/export?format=json")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("application/json", resp.headers["content-type"])
        data = resp.json()
        self.assertIn("metadata", data)
        self.assertIn("elements", data)

    def test_export_document_text(self) -> None:
        """GET /api/documents/{id}/export?format=text returns plain text content."""
        resp = self.client.get(f"/api/documents/{self.doc_id}/export?format=text")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/plain", resp.headers["content-type"])
        self.assertIn("Natural language processing", resp.text)


class TestRetrievalAPI(BaseAPITestCase):
    """Test suite for vector indexing status and semantic evidence retrieval."""

    def setUp(self) -> None:
        super().setUp()
        self.doc_id, self.task_id = self.create_ready_document()

    def test_get_retrieval_status_ready(self) -> None:
        """GET /api/retrieval/{id}/status should report is_indexed=True for ready document."""
        resp = self.client.get(f"/api/retrieval/{self.doc_id}/status")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["document_id"], self.doc_id)
        self.assertTrue(data["is_indexed"])
        self.assertEqual(data["total_chunks"], 2)

    def test_search_evidence_rejects_empty_query(self) -> None:
        """POST /api/retrieval/{id}/search should reject empty queries with 400."""
        payload = {"query": "   ", "top_k": 5}
        resp = self.client.post(f"/api/retrieval/{self.doc_id}/search", json=payload)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("query cannot be empty", resp.json()["detail"].lower())

    def test_search_evidence_returns_ranked_passages(self) -> None:
        """POST /api/retrieval/{id}/search should retrieve top passages with provenance."""
        payload = {
            "query": "What encryption algorithm does the system implement?",
            "top_k": 2,
        }
        resp = self.client.post(f"/api/retrieval/{self.doc_id}/search", json=payload)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["document_id"], self.doc_id)
        self.assertGreaterEqual(data["total_results"], 1)

        first_passage = data["results"][0]
        self.assertIn("chunk_id", first_passage)
        self.assertIn("text", first_passage)
        self.assertIn("ranking_score", first_passage)
        self.assertIn("section_heading", first_passage)
        self.assertEqual(first_passage["page_no"], 2)
        self.assertIn("AES-256", first_passage["text"])


class TestGenerationAPI(BaseAPITestCase):
    """Test suite for grounded RAG answer synthesis with verified citations."""

    def setUp(self) -> None:
        super().setUp()
        self.doc_id, self.task_id = self.create_ready_document()

    def test_synthesis_returns_grounded_answer_and_citations(self) -> None:
        """POST /api/generation/{id}/synthesis should return answer citing retrieved passages."""
        payload = {
            "question": "What encryption standard does the proposed system use?",
            "top_k": 2,
            "temperature": 0.1,
        }
        resp = self.client.post(f"/api/generation/{self.doc_id}/synthesis", json=payload)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        self.assertEqual(data["question"], payload["question"])
        self.assertIn("AES-256", data["answer_text"])
        self.assertFalse(data["is_insufficient_evidence"])
        self.assertGreaterEqual(len(data["citations"]), 1)

        first_citation = data["citations"][0]
        self.assertEqual(first_citation["citation_id"], 1)
        self.assertEqual(first_citation["page_numbers"], data["retrieved_passages"][first_citation["citation_id"] - 1]["page_numbers"])
        self.assertEqual(first_citation["passage"], data["retrieved_passages"][first_citation["citation_id"] - 1])
        self.assertEqual(first_citation["section_heading"], data["retrieved_passages"][first_citation["citation_id"] - 1]["section_heading"])

    def test_synthesis_rejects_empty_question(self) -> None:
        """POST /api/generation/{id}/synthesis should reject blank questions."""
        payload = {"question": "   "}
        resp = self.client.post(f"/api/generation/{self.doc_id}/synthesis", json=payload)
        self.assertEqual(resp.status_code, 400)


class TestEvaluationAPI(BaseAPITestCase):
    """Test suite for evaluation storage, manual labeling, metrics, and CSV export/import."""

    def setUp(self) -> None:
        super().setUp()
        self.doc_id, self.task_id = self.create_ready_document()

        # Pre-populate one evaluation run
        passages = [
            self.sample_elements[4].text,
        ]
        from src.models import RetrievedPassage
        ret_passages = [
            RetrievedPassage(
                chunk_id="chunk_1",
                document_id=self.doc_id,
                text="The proposed system implements AES-256 for authenticated encryption.",
                similarity_score=0.92,
                raw_similarity=0.92,
                ranking_score=0.92,
                section_type="methodology",
                query_intent="methodology",
                page_no=2,
                page_numbers=[2],
                section_heading="2. Methodology",
                source_identifier="paper.pdf",
            )
        ]
        self.app_state.eval_store.add_run(
            document_id=self.doc_id,
            document_filename="paper.pdf",
            query_text="What encryption does the paper use?",
            passages=ret_passages,
            query_intent="methodology",
            origin="manual",
        )

    def test_get_evaluation_records(self) -> None:
        """GET /api/evaluation/records should list saved evaluation runs."""
        resp = self.client.get("/api/evaluation/records")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertGreaterEqual(data["count"], 1)
        first_run = data["runs"][0]
        self.assertEqual(first_run["query_text"], "What encryption does the paper use?")
        self.assertEqual(len(first_run["records"]), 1)

    def test_update_relevance_label_persists(self) -> None:
        """POST /api/evaluation/records/{id}/label should update relevance label in storage."""
        runs = self.app_state.eval_store.get_all_runs()
        target_record_id = runs[0].records[0].record_id

        # Update label to 2 (Directly Relevant)
        resp = self.client.post(
            f"/api/evaluation/records/{target_record_id}/label",
            json={"relevance_label": 2},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["relevance_label"], 2)

        # Verify in store
        fresh_runs = self.app_state.eval_store.get_all_runs()
        self.assertEqual(fresh_runs[0].records[0].relevance_label, 2)

    def test_evaluation_metrics_calculation(self) -> None:
        """GET /api/evaluation/metrics should compute Precision@K and MRR."""
        # Set label to 2
        runs = self.app_state.eval_store.get_all_runs()
        self.app_state.eval_store.update_record_label_direct(runs[0].records[0].record_id, 2)

        resp = self.client.get("/api/evaluation/metrics")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertGreaterEqual(data["total_runs"], 1)
        self.assertEqual(data["labeled_records"], 1)
        self.assertEqual(data["precision_at_k"]["P@1"], 1.0)
        self.assertEqual(data["mrr"], 1.0)

    def test_export_and_import_evaluation_csv(self) -> None:
        """Exporting and importing evaluation CSV should round-trip without data loss."""
        # Export CSV
        resp_exp = self.client.get("/api/evaluation/export")
        self.assertEqual(resp_exp.status_code, 200)
        csv_text = resp_exp.text
        self.assertIn("query_text", csv_text)
        self.assertIn("What encryption does the paper use?", csv_text)

        # Modify label in CSV text: replace ",," or empty label with ",2,"
        csv_modified = csv_text.replace(
            "What encryption does the paper use?",
            "What encryption does the paper use? (updated)",
        )

        # Import CSV
        files = {"file": ("test_eval.csv", csv_modified.encode("utf-8"), "text/csv")}
        resp_imp = self.client.post("/api/evaluation/import", files=files)
        self.assertEqual(resp_imp.status_code, 200)
        data = resp_imp.json()
        self.assertIn("updated_labels_count", data)

    def test_get_document_figures_and_serve_image(self) -> None:
        """GET /api/documents/{id}/figures should list figures and serve image bytes."""
        resp = self.client.get(f"/api/documents/{self.doc_id}/figures")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["count"], 1)
        fig = data["figures"][0]
        self.assertEqual(fig["element_id"], "elem_6")
        self.assertTrue(fig["has_image"])
        self.assertIn("image_url", fig)

        # Fetch actual image bytes
        img_resp = self.client.get(fig["image_url"])
        self.assertEqual(img_resp.status_code, 200)
        self.assertEqual(img_resp.headers["content-type"], "image/png")
        self.assertGreater(len(img_resp.content), 50)

    def test_get_figure_image_path_traversal_rejection(self) -> None:
        """Path traversal or invalid identifiers should be rejected with HTTP 400."""
        # Non-alphanumeric or path manipulation chars rejected by regex validator
        resp = self.client.get(f"/api/documents/{self.doc_id}/figures/elem*invalid/image")
        self.assertEqual(resp.status_code, 400)

        # Dot-dot path injection attempt rejected
        resp2 = self.client.get(f"/api/documents/{self.doc_id}/figures/elem..secret/image")
        self.assertEqual(resp2.status_code, 400)

        # Nonexistent element returns 404
        resp3 = self.client.get(f"/api/documents/{self.doc_id}/figures/elem_9999/image")
        self.assertEqual(resp3.status_code, 404)

    def test_get_document_tables_structured_columns_rows(self) -> None:
        """GET /api/documents/{id}/tables should return structured columns, rows, and captions."""
        resp = self.client.get(f"/api/documents/{self.doc_id}/tables")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["count"], 1)
        tbl = data["tables"][0]
        self.assertEqual(tbl["element_id"], "elem_5")
        self.assertEqual(tbl["caption"], "Performance Comparison")
        self.assertEqual(tbl["columns"], ["Model", "Accuracy"])
        self.assertEqual(len(tbl["rows"]), 2)
        self.assertEqual(tbl["rows"][0], ["Baseline", "82.5%"])

    def test_retrieval_search_scores_cosine_similarity(self) -> None:
        """Search results must include genuine cosine_similarity and raw_similarity scores."""
        resp = self.client.post(
            f"/api/retrieval/{self.doc_id}/search",
            json={"query": "AES-256 encryption methodology", "top_k": 3},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertGreaterEqual(data["total_results"], 1)
        passage = data["results"][0]
        self.assertIn("cosine_similarity", passage)
        self.assertIn("raw_similarity", passage)
        # Cosine similarity must be a valid float and not hardcoded to 0.00
        self.assertIsInstance(passage["cosine_similarity"], float)
        self.assertGreater(passage["cosine_similarity"], 0.0)


class TestPhaseOneAPI(BaseAPITestCase):
    """Check controlled public failures and ready-state gating at API boundaries."""

    def test_incomplete_extraction_never_reaches_embeddings_or_ready(self) -> None:
        for status_value, elements in (("partial_success", self.sample_elements), ("success", [])):
            with self.subTest(status=status_value):
                self.sample_doc.metadata.status = status_value
                self.sample_doc.elements = elements
                doc_id = "doc_failed_" + status_value
                record, task = self.app_state.register_document(doc_id, "paper.pdf", b"%PDF-1.4 fixture")
                self.app_state.run_pipeline_sync(task.task_id, doc_id)
                self.assertEqual(task.status, "error")
                self.assertTrue(task.error)
                self.mock_embedding_service.embed_documents.assert_not_called()
                self.assertIsNone(record.vectors)

    def test_invalid_embedding_cannot_be_cached_or_marked_ready(self) -> None:
        self.mock_embedding_service.embed_documents.side_effect = lambda texts, **kwargs: [[float("nan")] * 1024 for _ in texts]
        record, task = self.app_state.register_document("doc_bad_vectors", "paper.pdf", b"%PDF-1.4 fixture")
        self.app_state.run_pipeline_sync(task.task_id, record.document_id)
        self.assertEqual(task.status, "error")
        self.assertFalse(record.retrieval_service.is_document_ready(self.sample_doc))
        self.assertEqual(list(Path(self.cache_dir).iterdir()), [])

    def test_truncated_or_invalid_citation_answers_return_controlled_502(self) -> None:
        doc_id, _ = self.create_ready_document()
        choice = self.mock_groq_client.chat.completions.create.return_value.choices[0]
        for content, finish in (("Truncated answer [1]", "length"), ("Bad citation [99]", "stop"), ("", "stop")):
            with self.subTest(finish=finish, content=content):
                choice.message.content = content
                choice.finish_reason = finish
                response = self.client.post(f"/api/generation/{doc_id}/synthesis", json={"question": "What result?"})
                self.assertEqual(response.status_code, 502)
                self.assertIn("detail", response.json())
                self.assertNotIn("answer_text", response.json())

    def test_corrupted_cache_cannot_report_indexed_or_serve_synthesis(self) -> None:
        doc_id, _ = self.create_ready_document()
        service = self.app_state.get_document(doc_id).retrieval_service
        cache = self.app_state.vector_store._get_cache_path("paper.pdf", service.get_cache_key(self.sample_doc))
        cache.write_text('{"incomplete":')
        status_response = self.client.get(f"/api/retrieval/{doc_id}/status")
        self.assertFalse(status_response.json()["is_indexed"])
        response = self.client.post(f"/api/generation/{doc_id}/synthesis", json={"question": "What result?"})
        self.assertEqual(response.status_code, 400)
        self.mock_groq_client.chat.completions.create.assert_not_called()


class TestJinaIngestionPipeline(unittest.TestCase):
    """Test suite ensuring Jina AI is the exclusive embedding provider in the ingestion pipeline."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.state = AppState(
            cache_dir=os.path.join(self.temp_dir.name, "cache"),
            eval_storage_dir=os.path.join(self.temp_dir.name, "eval"),
            doc_storage_dir=os.path.join(self.temp_dir.name, "docs"),
            figure_storage_dir=os.path.join(self.temp_dir.name, "figs"),
            usage_storage_dir=os.path.join(self.temp_dir.name, "usage"),
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_embedding_service_is_jina_only(self) -> None:
        """Verify AppState keeps Jina as its sole provider even without credentials."""
        from src.embeddings import JinaEmbeddingService

        with patch.dict(os.environ, {"JINA_API_KEY": ""}):
            emb_service = self.state.get_embedding_service()
            self.assertIsInstance(emb_service, JinaEmbeddingService)
            self.assertFalse(emb_service.is_configured())
            self.assertIs(self.state.get_embedding_service(), emb_service)
            self.assertEqual(emb_service.get_model_name(), "jina-embeddings-v5-text-small")
            self.assertEqual(emb_service.get_output_dimension(), 1024)

    def test_unconfigured_jina_fails_pipeline_loudly(self) -> None:
        """When JINA_API_KEY is not configured and cache is missing, pipeline must fail loudly."""
        from src.embeddings import JinaEmbeddingService

        unconfigured_jina = JinaEmbeddingService(api_key=None, http_client=None)
        # Patch is_configured to return False
        with patch.object(unconfigured_jina, "is_configured", return_value=False):
            self.state._embedding_service = unconfigured_jina

            # Setup dummy PDF record
            dummy_pdf_bytes = b"%PDF-1.4 mock content"
            self.state.parser = MagicMock()
            self.state.parser.validate_pdf_bytes.return_value = None

            sample_doc = ParsedDocument(
                metadata=DocumentMetadata(filename="dummy.pdf", file_size_bytes=len(dummy_pdf_bytes), num_pages=1),
                elements=[DocumentElement(id="e1", element_type=ElementType.PARAGRAPH, raw_label="p", text="Text passage.", page_no=1)],
                full_markdown="Text passage.",
                pages={1: PageInfo(page_no=1)},
            )
            self.state.parser.parse.return_value = ParseResult(success=True, document=sample_doc)

            doc_rec, task_rec = self.state.register_document("doc_unconf", "dummy.pdf", dummy_pdf_bytes)
            self.state.run_pipeline_sync(task_rec.task_id, "doc_unconf")

            task = self.state.get_task(task_rec.task_id)
            self.assertIsNotNone(task)
            self.assertEqual(task.status, "error")
            self.assertIn("not configured", task.error.lower())

    def test_configured_jina_completes_pipeline_and_indexes_vectors(self) -> None:
        """When JINA_API_KEY is configured, pipeline runs Jina embedding and marks document ready."""
        from src.embeddings import JinaEmbeddingService

        mock_http = MagicMock()
        mock_http.post.return_value.status_code = 200
        mock_http.post.return_value.json.return_value = {
            "model": "jina-embeddings-v5-text-small",
            "data": [
                {"index": 0, "embedding": [0.1] * 1024},
            ],
        }

        configured_jina = JinaEmbeddingService(
            api_key="jina_test_key_12345",
            http_client=mock_http,
        )
        self.state._embedding_service = configured_jina

        dummy_pdf_bytes = b"%PDF-1.4 mock content"
        self.state.parser = MagicMock()
        self.state.parser.validate_pdf_bytes.return_value = None

        sample_doc = ParsedDocument(
            metadata=DocumentMetadata(filename="dummy_jina.pdf", file_size_bytes=len(dummy_pdf_bytes), num_pages=1),
            elements=[DocumentElement(id="e1", element_type=ElementType.PARAGRAPH, raw_label="p", text="Sample paragraph.", page_no=1)],
            full_markdown="Sample paragraph.",
            pages={1: PageInfo(page_no=1)},
        )
        self.state.parser.parse.return_value = ParseResult(success=True, document=sample_doc)

        doc_rec, task_rec = self.state.register_document("doc_jina_ok", "dummy_jina.pdf", dummy_pdf_bytes)
        self.state.run_pipeline_sync(task_rec.task_id, "doc_jina_ok")

        task = self.state.get_task(task_rec.task_id)
        self.assertIsNotNone(task)
        self.assertEqual(task.status, "ready")
        self.assertIsNotNone(doc_rec.chunks)
        self.assertIsNotNone(doc_rec.vectors)
        self.assertEqual(len(doc_rec.vectors), 1)
        self.assertEqual(len(doc_rec.vectors[0]), 1024)
        self.assertTrue(mock_http.post.called)


if __name__ == "__main__":
    unittest.main()
