"""Document upload, layout analysis progress, and structured retrieval endpoints."""

from __future__ import annotations

import io
import json
import re
from pathlib import Path
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response, StreamingResponse
import pypdfium2 as pdfium
from PIL import Image

from src.api.schemas import (
    DocumentDetailResponse,
    DocumentOutlineResponse,
    DocumentUploadResponse,
    ExportResponse,
    FigureItem,
    FiguresResponse,
    OutlineItem,
    ProgressStatusResponse,
    TableItem,
    TablesResponse,
)
from src.api.state import AppState, get_app_state
from src.models import DocumentElement, ElementType


def _extract_element_image(file_bytes: bytes, page_no: Optional[int], bbox: Any) -> Optional[bytes]:
    """Extract and crop image from PDF page using pypdfium2."""
    if not file_bytes or not bbox:
        return None
    try:
        p_no = int(page_no) if page_no is not None else 1
        pdf = pdfium.PdfDocument(file_bytes)
        if p_no < 1 or p_no > len(pdf):
            return None
        page = pdf[p_no - 1]
        scale = 2.0
        bitmap = page.render(scale=scale)
        pil_image = bitmap.to_pil()
        page_w, page_h = page.get_size()

        coord_origin = getattr(bbox, "coord_origin", "BOTTOMLEFT")
        l, r = float(bbox.left), float(bbox.right)
        t, b = float(bbox.top), float(bbox.bottom)

        if "BOTTOMLEFT" in str(coord_origin).upper():
            crop_l = int(min(l, r) * scale)
            crop_r = int(max(l, r) * scale)
            crop_t = int((page_h - max(t, b)) * scale)
            crop_b = int((page_h - min(t, b)) * scale)
        else:
            crop_l = int(min(l, r) * scale)
            crop_r = int(max(l, r) * scale)
            crop_t = int(min(t, b) * scale)
            crop_b = int(max(t, b) * scale)

        img_w, img_h = pil_image.size
        crop_l = max(0, min(crop_l, img_w))
        crop_r = max(0, min(crop_r, img_w))
        crop_t = max(0, min(crop_t, img_h))
        crop_b = max(0, min(crop_b, img_h))

        if crop_r - crop_l < 5 or crop_b - crop_t < 5:
            return None

        cropped = pil_image.crop((crop_l, crop_t, crop_r, crop_b))
        buf = io.BytesIO()
        cropped.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return None

router = APIRouter(prefix="/documents", tags=["Documents"])


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_document(
    file: UploadFile = File(...),
    state: AppState = Depends(get_app_state),
) -> DocumentUploadResponse:
    """Upload a research paper PDF and initiate background parsing and vector indexing."""
    filename = file.filename or "document.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF research papers are supported (.pdf).",
        )

    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The uploaded PDF file is empty (0 bytes).",
        )

    # Validate PDF magic bytes
    val_err = state.parser.validate_pdf_bytes(file_bytes, filename)
    if val_err:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid PDF file: {val_err}",
        )

    document_id = state.compute_document_id(file_bytes, filename)

    # Check if this document already exists and is ready with valid vector index
    existing_doc = state.get_document(document_id)
    if existing_doc and existing_doc.parsed_doc:
        existing_task = state.get_task_by_document(document_id)
        retrieval_service = existing_doc.retrieval_service or SemanticRetrievalService(
            embedding_service=state.get_embedding_service(),
            vector_store=state.vector_store,
        )
        if existing_task and existing_task.status == "ready" and retrieval_service.is_document_ready(existing_doc.parsed_doc):
            return DocumentUploadResponse(
                document_id=document_id,
                task_id=existing_task.task_id,
                filename=filename,
                status="ready",
                message="Document was previously parsed and is ready to search.",
            )

    # Register document and task in state
    doc_record, task_record = state.register_document(
        document_id=document_id,
        filename=filename,
        file_bytes=file_bytes,
    )

    # Launch asynchronous pipeline
    await state.start_pipeline(task_record.task_id, document_id)

    return DocumentUploadResponse(
        document_id=document_id,
        task_id=task_record.task_id,
        filename=filename,
        status="processing",
        message="Document accepted. Layout analysis and vector indexing initiated.",
    )


@router.get(
    "/{document_id}/progress",
    summary="Server-Sent Events streaming progress updates",
)
async def stream_progress(
    document_id: str,
    state: AppState = Depends(get_app_state),
) -> StreamingResponse:
    """Subscribe to real-time Server-Sent Events (SSE) tracking document processing stages."""
    task = state.get_task_by_document(document_id)
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No processing task found for document '{document_id}'.",
        )

    async def event_generator():
        async for event in state.subscribe_task_events(task.task_id):
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get(
    "/{document_id}/status",
    response_model=ProgressStatusResponse,
    summary="Poll document processing status",
)
async def get_document_status(
    document_id: str,
    state: AppState = Depends(get_app_state),
) -> ProgressStatusResponse:
    """Get the current progress status of a document."""
    task = state.get_task_by_document(document_id)
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No document or task found with ID '{document_id}'.",
        )

    return ProgressStatusResponse(
        task_id=task.task_id,
        document_id=task.document_id,
        stage=task.stage,
        total_stages=task.total_stages,
        stage_name=task.stage_name,
        progress=task.progress,
        status=task.status,
        error=task.error,
        details=task.details,
    )


@router.get(
    "/{document_id}",
    response_model=DocumentDetailResponse,
    summary="Get structured document detail",
)
async def get_document_detail(
    document_id: str,
    page: Optional[int] = Query(None, description="Filter elements by page number"),
    type: Optional[str] = Query(None, description="Filter elements by type (paragraph, heading, table, etc.)"),
    state: AppState = Depends(get_app_state),
) -> DocumentDetailResponse:
    """Retrieve full structured document metadata and elements with optional filtering."""
    doc_record = state.get_document(document_id)
    if not doc_record or not doc_record.parsed_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found or parsing not complete.",
        )

    doc = doc_record.parsed_doc
    elements = doc.elements

    if page is not None:
        elements = [el for el in elements if el.page_no == page]

    if type:
        norm_type = type.strip().lower()
        elements = [el for el in elements if el.element_type.value.lower() == norm_type]

    return DocumentDetailResponse(
        document_id=document_id,
        metadata=doc.metadata.to_dict(),
        element_count=len(doc.elements),
        page_count=doc.metadata.num_pages,
        table_count=len(doc.get_tables()),
        figure_count=len(doc.get_figures()),
        elements=[el.to_dict() for el in elements],
    )


@router.get(
    "/{document_id}/outline",
    response_model=DocumentOutlineResponse,
    summary="Get hierarchical document outline",
)
async def get_document_outline(
    document_id: str,
    state: AppState = Depends(get_app_state),
) -> DocumentOutlineResponse:
    """Extract table of contents / outline headings."""
    doc_record = state.get_document(document_id)
    if not doc_record or not doc_record.parsed_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found or parsing not complete.",
        )

    doc = doc_record.parsed_doc
    sections = doc.get_sections()

    items = [
        OutlineItem(
            element_id=s.id,
            text=s.text,
            level=s.level or 2,
            page_no=s.page_no,
        )
        for s in sections
    ]

    return DocumentOutlineResponse(
        document_id=document_id,
        outline=items,
    )


@router.get(
    "/{document_id}/tables",
    response_model=TablesResponse,
    summary="Get extracted tables with row/column data",
)
async def get_document_tables(
    document_id: str,
    state: AppState = Depends(get_app_state),
) -> TablesResponse:
    """Retrieve all structured tables from the document."""
    doc_record = state.get_document(document_id)
    if not doc_record or not doc_record.parsed_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found or parsing not complete.",
        )

    tables = doc_record.parsed_doc.get_tables()
    items: List[TableItem] = []

    for t in tables:
        cols = list(t.table_data.columns) if t.table_data is not None else []
        rows = t.table_data.values.tolist() if t.table_data is not None else []
        items.append(
            TableItem(
                element_id=t.id,
                page_no=t.page_no,
                caption=t.caption,
                markdown=t.table_markdown or "",
                columns=[str(c) for c in cols],
                rows=rows,
            )
        )

    return TablesResponse(
        document_id=document_id,
        count=len(items),
        tables=items,
    )


@router.get(
    "/{document_id}/figures",
    response_model=FiguresResponse,
    summary="Get extracted figures and captions",
)
async def get_document_figures(
    document_id: str,
    state: AppState = Depends(get_app_state),
) -> FiguresResponse:
    """Retrieve all figures and picture elements."""
    doc_record = state.get_document(document_id)
    if not doc_record or not doc_record.parsed_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found or parsing not complete.",
        )

    figures = doc_record.parsed_doc.get_figures()
    items = []
    fig_dir = state.figure_storage_dir / document_id
    pdf_path = state.doc_storage_dir / f"{document_id}.pdf"
    has_pdf = bool(doc_record.file_bytes or pdf_path.exists())

    for f in figures:
        is_cached = (fig_dir / f"{f.id}.png").exists()
        has_img = is_cached or f.image is not None or (f.bbox is not None and has_pdf)
        img_url = f"/api/documents/{document_id}/figures/{f.id}/image" if has_img else None
        items.append(
            FigureItem(
                element_id=f.id,
                page_no=f.page_no,
                caption=f.caption,
                has_image=has_img,
                image_url=img_url,
            )
        )

    return FiguresResponse(
        document_id=document_id,
        count=len(items),
        figures=items,
    )


FIGURE_ID_REGEX = re.compile(r"^[a-zA-Z0-9_\-]+$")


@router.get(
    "/{document_id}/figures/{element_id}/image",
    summary="Get rendered image for a figure element",
)
async def get_figure_image(
    document_id: str,
    element_id: str,
    state: AppState = Depends(get_app_state),
) -> Response:
    """Return image bytes (PNG) for an extracted figure, using disk cache if available."""
    if not FIGURE_ID_REGEX.match(document_id) or not FIGURE_ID_REGEX.match(element_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid document or element identifier.",
        )

    # Secure disk cache validation (prevents directory traversal)
    base_cache_dir = (state.figure_storage_dir / document_id).resolve()
    cache_file = (base_cache_dir / f"{element_id}.png").resolve()
    try:
        cache_file.relative_to(base_cache_dir)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid asset path traversal.",
        )

    if cache_file.exists():
        try:
            return Response(
                content=cache_file.read_bytes(),
                media_type="image/png",
                headers={"Cache-Control": "public, max-age=86400"},
            )
        except Exception:
            pass

    doc_record = state.get_document(document_id)
    if not doc_record or not doc_record.parsed_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found.",
        )

    # Locate element in parsed_doc
    target_element = None
    for el in doc_record.parsed_doc.elements:
        if el.id == element_id:
            target_element = el
            break

    if not target_element:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Element '{element_id}' not found in document.",
        )

    png_bytes: Optional[bytes] = None

    # 1. Element has in-memory PIL image
    if target_element.image is not None:
        try:
            buf = io.BytesIO()
            target_element.image.save(buf, format="PNG")
            png_bytes = buf.getvalue()
        except Exception:
            png_bytes = None

    # 2. Extract on-demand via pypdfium2 using bounding box and PDF bytes
    if not png_bytes and target_element.bbox:
        pdf_bytes = doc_record.file_bytes
        if not pdf_bytes:
            persisted_pdf = state.doc_storage_dir / f"{document_id}.pdf"
            if persisted_pdf.exists():
                try:
                    pdf_bytes = persisted_pdf.read_bytes()
                except Exception:
                    pdf_bytes = None

        if pdf_bytes:
            png_bytes = _extract_element_image(
                pdf_bytes,
                target_element.page_no,
                target_element.bbox,
            )

    if not png_bytes:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No image could be extracted for element '{element_id}'.",
        )

    # Persist to disk cache
    try:
        base_cache_dir.mkdir(parents=True, exist_ok=True)
        cache_file.write_bytes(png_bytes)
    except Exception:
        pass

    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@router.get(
    "/{document_id}/export",
    summary="Export document in JSON, Markdown, or Plain Text format",
)
async def export_document(
    document_id: str,
    format: str = Query("json", pattern="^(json|markdown|text)$"),
    state: AppState = Depends(get_app_state),
) -> Response:
    """Export the structured document in Markdown, JSON, or Plain Text format."""
    doc_record = state.get_document(document_id)
    if not doc_record or not doc_record.parsed_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found or parsing not complete.",
        )

    doc = doc_record.parsed_doc
    filename = doc.metadata.filename or "document.pdf"

    if format == "markdown":
        content = doc.full_markdown
        return Response(
            content=content,
            media_type="text/markdown",
            headers={"Content-Disposition": f'attachment; filename="{filename}.md"'},
        )
    elif format == "text":
        content = "\n\n".join(el.text for el in doc.elements if el.text)
        return Response(
            content=content,
            media_type="text/plain",
            headers={"Content-Disposition": f'attachment; filename="{filename}.txt"'},
        )
    else:
        # Structured JSON
        data = {
            "metadata": doc.metadata.to_dict(),
            "elements": [el.to_dict() for el in doc.elements],
        }
        return Response(
            content=json.dumps(data, indent=2, ensure_ascii=False),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{filename}.json"'},
        )
