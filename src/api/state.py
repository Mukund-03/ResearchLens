"""State management and background pipeline orchestrator for ResearchLens API."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass
import hashlib
import io
import json
import logging
import os
from pathlib import Path
from typing import Any, AsyncGenerator, Callable, Dict, Iterator, List, Optional, Set, TYPE_CHECKING
import uuid
import threading
from fastapi import Depends
from src.api.auth import Principal, require_user

from src.chunker import LayoutAwareChunker
from src.embeddings import EmbeddingService, JinaEmbeddingService, VoyageEmbeddingService
from src.evaluation import EvaluationStore
from src.generation import GenerationService
from src.validation import validate_extraction
from src.models import ParsedDocument, TextChunk
from src.parser import DoclingParser
from src.retrieval import SemanticRetrievalService
from src.storage import LocalVectorStore
from src.usage import UsageStore

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from src.cloud.repository import CloudState


@dataclass
class DocumentRecord:
    """In-memory active document entry."""
    document_id: str
    filename: str
    file_bytes: bytes
    created_at: str
    parsed_doc: Optional[ParsedDocument] = None
    chunks: Optional[List[TextChunk]] = None
    vectors: Optional[List[List[float]]] = None
    retrieval_service: Optional[SemanticRetrievalService] = None
    active_revision_id: Optional[str] = None


@dataclass
class TaskRecord:
    """Background processing task tracking a document through parsing and indexing."""
    task_id: str
    document_id: str
    filename: str
    stage: int = 1
    total_stages: int = 5
    stage_name: str = "Validate & Hash"
    progress: float = 0.0
    status: str = "pending"  # "pending", "processing", "ready", "error"
    error: Optional[str] = None
    details: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    subscribers: Set[asyncio.Queue] = field(default_factory=set)

    def to_dict(self) -> dict[str, Any]:
        """Convert task state to JSON-serializable dictionary."""
        return {
            "task_id": self.task_id,
            "document_id": self.document_id,
            "filename": self.filename,
            "stage": self.stage,
            "total_stages": self.total_stages,
            "stage_name": self.stage_name,
            "progress": round(self.progress, 3),
            "status": self.status,
            "error": self.error,
            "details": self.details,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class AppState:
    """Centralized, thread-safe application state for ResearchLens API."""

    def __init__(
        self,
        cache_dir: str = ".cache/embeddings",
        eval_storage_dir: str = "data/evaluation",
        doc_storage_dir: str = "data/documents",
        figure_storage_dir: str = "data/figures",
        usage_storage_dir: str = "data/usage",
        parser: Optional[DoclingParser] = None,
        embedding_service: Optional[EmbeddingService] = None,
        generation_service: Optional[GenerationService] = None,
        usage_store: Optional[UsageStore] = None,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.vector_store = LocalVectorStore(cache_dir=self.cache_dir)

        self.eval_store = EvaluationStore(storage_dir=eval_storage_dir)
        self.usage_store = usage_store or UsageStore(storage_dir=usage_storage_dir)
        self.doc_storage_dir = Path(doc_storage_dir)
        self.doc_storage_dir.mkdir(parents=True, exist_ok=True)
        self.figure_storage_dir = Path(figure_storage_dir)
        self.figure_storage_dir.mkdir(parents=True, exist_ok=True)

        self.parser = parser or DoclingParser(
            do_ocr=False,
            generate_page_images=True,
            do_table_structure=True,
        )

        # Lazy / environment-configured services
        self._embedding_service = embedding_service
        self._generation_service = generation_service

        self._documents: Dict[str, DocumentRecord] = {}
        self._tasks: Dict[str, TaskRecord] = {}
        self._doc_to_task: Dict[str, str] = {}
        self._lock = asyncio.Lock()
        self._subscriber_lock = threading.Lock()

    def get_embedding_service(self) -> EmbeddingService:
        """Get or lazily initialize JinaEmbeddingService (sole active provider, no Voyage fallback)."""
        if self._embedding_service is None:
            self._embedding_service = JinaEmbeddingService()
        return self._embedding_service

    def get_generation_service(self) -> GenerationService:
        """Get or lazily initialize GenerationService with usage store tracking."""
        if self._generation_service is None or not self._generation_service.is_configured():
            self._generation_service = GenerationService(usage_store=self.usage_store)
        return self._generation_service

    def compute_document_id(self, file_bytes: bytes, filename: str) -> str:
        """Compute deterministic document ID based on content hash."""
        h = hashlib.sha256(file_bytes).hexdigest()[:16]
        return f"doc_{h}"

    def register_document(
        self,
        document_id: str,
        filename: str,
        file_bytes: bytes,
    ) -> tuple[DocumentRecord, TaskRecord]:
        """Register a document and create a corresponding processing task."""
        # Persist original uploaded PDF to disk for permanence
        doc_dir = self.doc_storage_dir
        try:
            doc_dir.mkdir(parents=True, exist_ok=True)
            pdf_path = doc_dir / f"{document_id}.pdf"
            pdf_path.write_bytes(file_bytes)
            meta_path = doc_dir / f"{document_id}.meta.json"
            meta_path.write_text(
                json.dumps({
                    "document_id": document_id,
                    "filename": filename,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "size_bytes": len(file_bytes),
                }, indent=2),
                encoding="utf-8",
            )
        except Exception as exc:
            logger.warning("Could not persist uploaded PDF to doc_storage_dir: %s", exc)

        doc_record = DocumentRecord(
            document_id=document_id,
            filename=filename,
            file_bytes=file_bytes,
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        task_id = f"task_{uuid.uuid4().hex[:12]}"
        task_record = TaskRecord(
            task_id=task_id,
            document_id=document_id,
            filename=filename,
        )

        self._documents[document_id] = doc_record
        self._tasks[task_id] = task_record
        self._doc_to_task[document_id] = task_id

        return doc_record, task_record

    def get_document(self, document_id: str) -> Optional[DocumentRecord]:
        """Retrieve document record by document ID, auto-restoring from disk if needed."""
        rec = self._documents.get(document_id)
        if rec is not None:
            return rec

        # Check persistent storage
        pdf_path = self.doc_storage_dir / f"{document_id}.pdf"
        meta_path = self.doc_storage_dir / f"{document_id}.meta.json"
        if pdf_path.exists():
            try:
                file_bytes = pdf_path.read_bytes()
                filename = "document.pdf"
                created_at = datetime.now(timezone.utc).isoformat()
                if meta_path.exists():
                    try:
                        meta = json.loads(meta_path.read_text(encoding="utf-8"))
                        filename = meta.get("filename", filename)
                        created_at = meta.get("created_at", created_at)
                    except Exception:
                        pass

                parse_res = self.parser.parse(file_bytes, filename)
                if parse_res.success and parse_res.document:
                    validate_extraction(parse_res.document)
                    chunker = LayoutAwareChunker()
                    chunks = chunker.chunk(parse_res.document)
                    retrieval_service = SemanticRetrievalService(
                        embedding_service=self.get_embedding_service(),
                        vector_store=self.vector_store,
                        chunker=chunker,
                    )
                    doc_rec = DocumentRecord(
                        document_id=document_id,
                        filename=filename,
                        file_bytes=file_bytes,
                        created_at=created_at,
                        parsed_doc=parse_res.document,
                        chunks=chunks,
                        retrieval_service=retrieval_service,
                    )
                    self._documents[document_id] = doc_rec
                    return doc_rec
            except Exception as exc:
                logger.warning("Failed to restore document %s from disk: %s", document_id, exc)

        return None

    def get_task(self, task_id: str) -> Optional[TaskRecord]:
        """Retrieve task record by task ID."""
        return self._tasks.get(task_id)

    def get_task_by_document(self, document_id: str) -> Optional[TaskRecord]:
        """Retrieve latest task record for a document ID, synthesizing ready state if restored and indexed."""
        task_id = self._doc_to_task.get(document_id)
        if task_id:
            return self._tasks.get(task_id)
        doc = self.get_document(document_id)
        if doc and doc.parsed_doc:
            retrieval_service = doc.retrieval_service or SemanticRetrievalService(
                embedding_service=self.get_embedding_service(),
                vector_store=self.vector_store,
            )
            is_ready = retrieval_service.is_document_ready(doc.parsed_doc)
            task = TaskRecord(
                task_id=f"restored_{document_id}",
                document_id=document_id,
                filename=doc.filename,
                stage=5 if is_ready else 4,
                stage_name="Ready" if is_ready else "Needs Indexing",
                progress=1.0 if is_ready else 0.8,
                status="ready" if is_ready else "pending",
                details="Document restored from persistent storage." if is_ready else "Document parsed but requires vector embedding.",
            )
            self._tasks[task.task_id] = task
            self._doc_to_task[document_id] = task.task_id
            return task
        return None

    def update_task_progress(
        self,
        task_id: str,
        stage: int,
        stage_name: str,
        progress: float,
        status: str = "processing",
        details: Optional[str] = None,
        error: Optional[str] = None,
    ) -> None:
        """Update task progress and push notification to all SSE subscribers."""
        task = self._tasks.get(task_id)
        if not task:
            return

        task.stage = stage
        task.stage_name = stage_name
        task.progress = max(0.0, min(1.0, progress))
        task.status = status
        task.details = details
        task.error = error
        task.updated_at = datetime.now(timezone.utc).isoformat()

        msg = task.to_dict()
        # Broadcast to any active SSE subscribers
        with self._subscriber_lock:
            subscribers = list(task.subscribers)
        for queue in subscribers:
            loop = getattr(queue,'_researchlens_loop',None)
            if loop is not None and not loop.is_closed():
                def deliver(q: asyncio.Queue = queue, snapshot: dict = msg) -> None:
                    # Coalesce progress; retain the newest/terminal snapshot.
                    if q.full():q.get_nowait()
                    q.put_nowait(snapshot)
                loop.call_soon_threadsafe(deliver)

    async def subscribe_task_events(self, task_id: str) -> AsyncGenerator[dict[str, Any], None]:
        """Subscribe to Server-Sent Events for a processing task."""
        task = self._tasks.get(task_id)
        if not task:
            return

        queue: asyncio.Queue = asyncio.Queue(maxsize=1)
        queue._researchlens_loop = asyncio.get_running_loop()
        with self._subscriber_lock:
            if len(task.subscribers)>=2 or sum(len(t.subscribers) for t in self._tasks.values())>=16:
                from fastapi import HTTPException
                raise HTTPException(429,'Progress subscription capacity exceeded')
            task.subscribers.add(queue)

        try:
            initial = task.to_dict()
            yield initial
            if initial['status'] in ('ready','error'):return
            while True:
                try:data = await asyncio.wait_for(queue.get(),15)
                except TimeoutError:data=task.to_dict()
                yield data
                if data.get("status") in ("ready", "error"):
                    break
        finally:
            with self._subscriber_lock:
                task.subscribers.discard(queue)

    def run_pipeline_sync(
        self,
        task_id: str,
        document_id: str,
    ) -> None:
        """Synchronous execution of the 5-stage pipeline designed to run in a background thread."""
        doc_record = self._documents.get(document_id)
        if not doc_record:
            self.update_task_progress(
                task_id=task_id,
                stage=1,
                stage_name="Initialization",
                progress=0.0,
                status="error",
                error=f"Document {document_id} not found in state.",
            )
            return

        logger.info(
            "[Pipeline Started] Document ID: %s | Filename: %s | Size: %d bytes | Task ID: %s",
            document_id,
            doc_record.filename,
            len(doc_record.file_bytes),
            task_id,
        )

        try:
            # Stage 1: Validate & Hash
            self.update_task_progress(
                task_id=task_id,
                stage=1,
                stage_name="Validate & Hash",
                progress=0.1,
                status="processing",
                details="Validating PDF header and computing content fingerprint...",
            )
            val_err = self.parser.validate_pdf_bytes(doc_record.file_bytes, doc_record.filename)
            if val_err:
                raise ValueError(f"Invalid PDF: {val_err}")

            # Stage 2: Docling Layout Analysis
            self.update_task_progress(
                task_id=task_id,
                stage=2,
                stage_name="Docling Layout Analysis",
                progress=0.25,
                status="processing",
                details="Parsing layout, columns, tables, and typography...",
            )
            parse_result = self.parser.parse(doc_record.file_bytes, doc_record.filename)
            if not parse_result.success or not parse_result.document:
                raise RuntimeError(parse_result.error_message or "Docling parsing failed.")

            parsed_doc = parse_result.document
            validate_extraction(parsed_doc)
            doc_record.parsed_doc = parsed_doc
            num_elements = len(parsed_doc.elements)
            num_pages = parsed_doc.metadata.num_pages
            num_sections = len(parsed_doc.get_sections())
            num_figures = len(parsed_doc.get_figures())
            num_tables = len(parsed_doc.get_tables())

            logger.info(
                "[Layout Analysis Complete] Document ID: %s | Pages: %d | Elements: %d | Sections: %d | Tables: %d | Figures: %d",
                document_id,
                num_pages,
                num_elements,
                num_sections,
                num_tables,
                num_figures,
            )

            # Stage 3: Structure Normalization & Figure Asset Extraction
            self.update_task_progress(
                task_id=task_id,
                stage=3,
                stage_name="Structure Normalization",
                progress=0.45,
                status="processing",
                details=f"Normalized {num_elements} elements across {num_pages} pages. Extracting figure assets...",
            )

            # Pre-extract and persist figure images to disk
            extracted_fig_count = 0
            try:
                from src.pdf_images import extract_element_image
                fig_dir = self.figure_storage_dir / document_id
                fig_dir.mkdir(parents=True, exist_ok=True)
                for f in parsed_doc.get_figures():
                    fig_path = fig_dir / f"{f.id}.png"
                    if not fig_path.exists():
                        img_bytes = None
                        if f.image is not None:
                            try:
                                buf = io.BytesIO()
                                f.image.save(buf, format="PNG")
                                img_bytes = buf.getvalue()
                            except Exception:
                                img_bytes = None
                        if not img_bytes and doc_record.file_bytes and f.bbox:
                            img_bytes = extract_element_image(
                                doc_record.file_bytes,
                                f.page_no or 1,
                                f.bbox,
                            )
                        if img_bytes:
                            fig_path.write_bytes(img_bytes)
                            extracted_fig_count += 1
            except Exception as fig_exc:
                logger.warning("Error pre-extracting figure assets: %s", fig_exc)

            logger.info(
                "[Figure Extraction] Document ID: %s | Total Figures: %d | Newly Saved Figures: %d",
                document_id,
                num_figures,
                extracted_fig_count,
            )

            # Stage 4: Semantic Chunking
            self.update_task_progress(
                task_id=task_id,
                stage=4,
                stage_name="Semantic Chunking",
                progress=0.60,
                status="processing",
                details="Chunking into section-aware, layout-grounded passages...",
            )
            chunker = LayoutAwareChunker()
            chunks = chunker.chunk(parsed_doc)
            doc_record.chunks = chunks

            logger.info(
                "[Semantic Chunking Complete] Document ID: %s | Chunks Created: %d",
                document_id,
                len(chunks),
            )

            # Stage 5: Vector Indexing & Caching
            self.update_task_progress(
                task_id=task_id,
                stage=5,
                stage_name="Vector Indexing",
                progress=0.75,
                status="processing",
                details="Checking embedding cache and indexing vectors...",
            )

            embedding_service = self.get_embedding_service()
            retrieval_service = SemanticRetrievalService(
                embedding_service=embedding_service,
                vector_store=self.vector_store,
                chunker=chunker,
            )
            doc_record.retrieval_service = retrieval_service

            model_name = embedding_service.get_model_name()
            dimension = embedding_service.get_output_dimension()
            provider_name = "Jina AI" if isinstance(embedding_service, JinaEmbeddingService) else type(embedding_service).__name__

            logger.info(
                "[Vector Indexing Starting] Document ID: %s | Provider: %s | Model: %s | Dimension: %d | Configured: %s",
                document_id,
                provider_name,
                model_name,
                dimension,
                embedding_service.is_configured(),
            )

            def progress_cb(completed: int, total: int, status_text: str) -> None:
                calc_progress = 0.75 + (0.24 * (completed / total)) if total > 0 else 0.85
                self.update_task_progress(
                    task_id=task_id,
                    stage=5,
                    stage_name="Vector Indexing",
                    progress=calc_progress,
                    status="processing",
                    details=status_text,
                )

            def wait_cb(wait_seconds: float, reason_text: str) -> None:
                self.update_task_progress(
                    task_id=task_id,
                    stage=5,
                    stage_name="Vector Indexing",
                    progress=0.85,
                    status="processing",
                    details=f"Pacing: {reason_text} ({wait_seconds:.1f}s)",
                )

            # Check if API key is configured before indexing
            if embedding_service.is_configured():
                chunks, vectors = retrieval_service.index_document(
                    doc=parsed_doc,
                    progress_callback=progress_cb,
                    wait_callback=wait_cb,
                )
                doc_record.chunks = chunks
                doc_record.vectors = vectors
                logger.info(
                    "[Vector Indexing Complete] Document ID: %s | Successfully indexed %d vectors (dimension: %d) with provider: %s",
                    document_id,
                    len(vectors),
                    dimension,
                    provider_name,
                )
            else:
                # Check if document was previously indexed and cached
                if retrieval_service.is_document_ready(parsed_doc):
                    logger.info(
                        "[Vector Indexing Cache Hit] Document ID: %s | Loading cached vectors for model '%s'",
                        document_id,
                        model_name,
                    )
                    chunks, vectors = retrieval_service.index_document(doc=parsed_doc)
                    doc_record.chunks = chunks
                    doc_record.vectors = vectors
                    logger.info(
                        "[Vector Indexing Restored] Document ID: %s | Restored %d vectors from cache",
                        document_id,
                        len(vectors),
                    )
                else:
                    logger.error(
                        "[Vector Indexing Failed] Embedding provider '%s' is not configured. JINA_API_KEY is missing.",
                        provider_name,
                    )
                    raise RuntimeError(
                        f"Embedding provider '{provider_name}' is not configured. "
                        "Please set JINA_API_KEY in your .env file or environment variables."
                    )

            if not doc_record.chunks or not doc_record.vectors or not retrieval_service.is_document_ready(parsed_doc):
                raise RuntimeError("Index validation failed; document cannot be marked ready.")

            # Done!
            self.update_task_progress(
                task_id=task_id,
                stage=5,
                stage_name="Ready",
                progress=1.0,
                status="ready",
                details="Document parsing and indexing complete.",
            )
            logger.info(
                "[Pipeline Complete] Document ID: %s is READY (chunks=%d, vectors=%d)",
                document_id,
                len(doc_record.chunks or []),
                len(doc_record.vectors or []),
            )

        except Exception as exc:
            logger.exception("Error executing pipeline for %s: %s", document_id, exc)
            self.update_task_progress(
                task_id=task_id,
                stage=task_id_stage(self._tasks.get(task_id)),
                stage_name="Pipeline Error",
                progress=1.0,
                status="error",
                error=str(exc),
                details=f"Pipeline failed: {exc}",
            )

    async def start_pipeline(self, task_id: str, document_id: str) -> None:
        """Launch background pipeline in a thread without blocking FastAPI event loop."""
        asyncio.create_task(
            asyncio.to_thread(self.run_pipeline_sync, task_id, document_id)
        )


def task_id_stage(task: Optional[TaskRecord]) -> int:
    """Helper to get current stage safely."""
    return task.stage if task else 1


# Global state singleton
_GLOBAL_APP_STATE: Optional[AppState] = None


def get_app_state(user: Principal = Depends(require_user)) -> Iterator[CloudState]:
    """Production uses request-scoped cloud data only; tests explicitly override it."""
    from src.cloud.repository import CloudState
    from src.cloud.runtime import get_runtime
    state = CloudState(get_runtime(), user)
    try:
        yield state
    finally:
        state.close()


def set_app_state(state: AppState) -> None:
    """Set custom AppState (useful for tests with mocks)."""
    global _GLOBAL_APP_STATE
    _GLOBAL_APP_STATE = state
