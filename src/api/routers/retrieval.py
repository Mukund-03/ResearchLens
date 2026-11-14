"""Evidence search and retrieval endpoints."""

from __future__ import annotations

from typing import Any
from fastapi import APIRouter, Depends, HTTPException, status

from src.api.schemas import RetrievalStatusResponse, SearchRequest, SearchResponse
from src.api.state import AppState, get_app_state
from src.api.execution import bounded
from src.provider_policy import ProviderError
from src.observability import safe_event
from src.models import RetrievalResult
import logging
from src.retrieval import RankingConfig, SemanticRetrievalService, classify_query_intent

router = APIRouter(prefix="/retrieval", tags=["Retrieval"])


@router.get(
    "/{document_id}/status",
    response_model=RetrievalStatusResponse,
    summary="Get document indexing status in vector store",
)
@bounded("read")
def get_retrieval_status(
    document_id: str,
    state: AppState = Depends(get_app_state),
) -> RetrievalStatusResponse:
    """Check whether a document is fully indexed and ready for semantic search."""
    doc_record = state.get_document(document_id)
    if not doc_record or not doc_record.parsed_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found or parsing not complete.",
        )

    doc = doc_record.parsed_doc
    retrieval_service = doc_record.retrieval_service
    if not retrieval_service:
        emb_service = state.get_embedding_service()
        retrieval_service = SemanticRetrievalService(
            embedding_service=emb_service,
            vector_store=state.vector_store,
        )
        doc_record.retrieval_service = retrieval_service

    is_ready = retrieval_service.is_document_ready(doc)
    cache_key = retrieval_service.get_cache_key(doc)
    total_chunks = len(doc_record.chunks) if doc_record.chunks else 0
    indexed_chunks = total_chunks if is_ready else (len(doc_record.vectors) if doc_record.vectors else 0)

    return RetrievalStatusResponse(
        document_id=document_id,
        is_indexed=is_ready,
        total_chunks=total_chunks,
        indexed_chunks=indexed_chunks,
        cache_key=cache_key,
    )


@router.post(
    "/{document_id}/search",
    response_model=SearchResponse,
    summary="Search top-k evidence passages for a research question",
)
@bounded("retrieval")
def search_evidence(
    document_id: str,
    request: SearchRequest,
    state: AppState = Depends(get_app_state),
) -> SearchResponse:
    """Retrieve top-k evidence passages grounded in section hierarchy and cosine similarity."""
    clean_query = request.query.strip()
    if not clean_query:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Search query cannot be empty.",
        )

    doc_record = state.get_document(document_id)
    if not doc_record or not doc_record.parsed_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found or parsing not complete.",
        )

    doc = doc_record.parsed_doc
    retrieval_service = doc_record.retrieval_service
    if not retrieval_service:
        emb_service = state.get_embedding_service()
        retrieval_service = SemanticRetrievalService(
            embedding_service=emb_service,
            vector_store=state.vector_store,
        )
        doc_record.retrieval_service = retrieval_service

    if not retrieval_service.is_document_ready(doc):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Document '{doc.metadata.filename}' is not indexed or indexing has not completed. Please wait until indexing completes.",
        )

    if request.ranking_config:
        from dataclasses import fields
        import math
        allowed = {field.name for field in fields(RankingConfig)}
        if any(key not in allowed or (type(value) is not bool if key=='enabled' else
                type(value) not in (float,int) or not math.isfinite(value) or abs(value)>0.1)
                for key,value in request.ranking_config.items()):
            raise HTTPException(400, "Invalid ranking configuration")
    ranking_cfg = None
    if request.ranking_config:
        try:
            ranking_cfg = RankingConfig(**request.ranking_config)
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid ranking configuration: {exc}",
            )

    try:
        if isinstance(retrieval_service, SemanticRetrievalService):
            retrieval = retrieval_service.find_evidence_with_diagnostics(
                query=clean_query, doc=doc, top_k=request.top_k,
                require_ready=True, ranking_config=ranking_cfg)
        else:
            # Preserve the historical adapter interface, as synthesis already does.
            retrieval = RetrievalResult(retrieval_service.find_evidence(
                query=clean_query, doc=doc, top_k=request.top_k,
                require_ready=True, ranking_config=ranking_cfg))
        passages = retrieval.passages
    except ProviderError:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Evidence search failed. Please retry.",
        )

    query_intent = classify_query_intent(clean_query).value

    # Persist search query to evaluation store automatically
    record_content = not hasattr(state,'runtime') or state.runtime.settings.record_search_evaluations
    if passages and record_content:
        try:
            state.eval_store.add_run(
                document_id=document_id,
                document_filename=doc.metadata.filename or "document.pdf",
                query_text=clean_query,
                passages=passages,
                query_intent=query_intent,
                origin="manual",
            )
        except Exception:
            # Do not fail search if evaluation storage encounters an issue
            safe_event(logging.getLogger(__name__), 'telemetry_failed', code='evaluation_write_failed',document_id=document_id)

    return SearchResponse(
        document_id=document_id,
        query=clean_query,
        query_intent=query_intent,
        total_results=len(passages),
        results=[p.to_dict() for p in passages],
        retrieval_diagnostics=retrieval.diagnostics,
    )
