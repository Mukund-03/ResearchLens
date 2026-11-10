"""Retrieval evaluation, relevance labeling, draft dataset generation, and CSV export/import endpoints."""

from __future__ import annotations

import io
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response

from src.api.schemas import (
    DraftDatasetRequest,
    LabelUpdateRequest,
)
from src.api.state import AppState, get_app_state
from src.evaluation import generate_draft_evaluation_dataset

router = APIRouter(prefix="/evaluation", tags=["Evaluation"])


@router.get(
    "/records",
    summary="Get all evaluation runs and retrieved passage records",
)
def get_evaluation_runs(
    document_id: Optional[str] = Query(None, description="Filter runs by document ID"),
    state: AppState = Depends(get_app_state),
) -> Dict[str, Any]:
    """Retrieve all saved evaluation query runs with full passage text and relevance labels."""
    runs = state.eval_store.get_all_runs()
    if document_id:
        runs = [r for r in runs if r.document_id == document_id]

    return {
        "count": len(runs),
        "runs": [r.to_dict() for r in runs],
    }


@router.post(
    "/records/{record_id}/label",
    summary="Update relevance label for an evaluation passage record",
)
def update_relevance_label(
    record_id: str,
    request: LabelUpdateRequest,
    state: AppState = Depends(get_app_state),
) -> Dict[str, Any]:
    """Assign or update a relevance label (2: relevant, 1: partially relevant, 0: irrelevant, null: unlabeled)."""
    updated = state.eval_store.update_record_label_direct(
        record_id=record_id,
        label=request.relevance_label,
    )
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Evaluation record with ID '{record_id}' not found.",
        )

    return {
        "success": True,
        "record_id": record_id,
        "relevance_label": request.relevance_label,
    }


@router.get(
    "/metrics",
    summary="Compute retrieval benchmark quality metrics (Precision@K, MRR, NDCG)",
)
def get_evaluation_metrics(
    state: AppState = Depends(get_app_state),
) -> Dict[str, Any]:
    """Calculate retrieval quality metrics from labeled records."""
    runs = state.eval_store.get_all_runs()
    total_runs = len(runs)
    total_records = sum(len(r.records) for r in runs)
    all_records = [rec for r in runs for rec in r.records]

    labeled = [rec for rec in all_records if rec.relevance_label is not None]
    unlabeled = [rec for rec in all_records if rec.relevance_label is None]

    rel_2 = sum(1 for rec in labeled if rec.relevance_label == 2)
    part_1 = sum(1 for rec in labeled if rec.relevance_label == 1)
    irr_0 = sum(1 for rec in labeled if rec.relevance_label == 0)

    # Precision@K for k in (1, 3, 5)
    precisions: Dict[str, float] = {}
    for k in (1, 3, 5):
        k_recs = [rec for rec in labeled if rec.rank <= k]
        if k_recs:
            # Positive relevance = directly relevant (2) or partially relevant (1)
            pos_recs = sum(1 for rec in k_recs if (rec.relevance_label or 0) >= 1)
            precisions[f"P@{k}"] = round(pos_recs / len(k_recs), 4)
        else:
            precisions[f"P@{k}"] = 0.0

    # Mean Reciprocal Rank (MRR)
    reciprocal_ranks: List[float] = []
    for r in runs:
        # Find first relevant item (label >= 1)
        first_rel_rank: Optional[int] = None
        for rec in sorted(r.records, key=lambda x: x.rank):
            if (rec.relevance_label or 0) >= 1:
                first_rel_rank = rec.rank
                break
        if first_rel_rank is not None:
            reciprocal_ranks.append(1.0 / first_rel_rank)
        elif any(rec.relevance_label is not None for rec in r.records):
            reciprocal_ranks.append(0.0)

    mrr = round(sum(reciprocal_ranks) / len(reciprocal_ranks), 4) if reciprocal_ranks else 0.0

    return {
        "total_runs": total_runs,
        "total_records": total_records,
        "labeled_records": len(labeled),
        "unlabeled_records": len(unlabeled),
        "label_breakdown": {
            "directly_relevant_2": rel_2,
            "partially_relevant_1": part_1,
            "irrelevant_0": irr_0,
            "unlabeled": len(unlabeled),
        },
        "precision_at_k": precisions,
        "mrr": mrr,
    }


@router.post(
    "/draft-dataset/{document_id}",
    summary="Generate draft questions locally and retrieve evidence using Jina query embeddings",
)
def generate_draft_dataset(
    document_id: str,
    request: DraftDatasetRequest = DraftDatasetRequest(),
    state: AppState = Depends(get_app_state),
) -> Dict[str, Any]:
    """Generate ground-truth candidate queries from paper section headers and text."""
    doc_record = state.get_document(document_id)
    if not doc_record or not doc_record.parsed_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document '{document_id}' not found or parsing not complete.",
        )

    doc = doc_record.parsed_doc
    retrieval_service = doc_record.retrieval_service
    if not retrieval_service or not retrieval_service.is_document_ready(doc):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Document '{doc.metadata.filename}' is not indexed yet.",
        )

    cached_data = retrieval_service.vector_store.load(
        doc_record.document_id,
        retrieval_service.get_cache_key(doc),
    )
    if not cached_data:
        cached_data = retrieval_service.vector_store.load(
            doc.metadata.filename or "document.pdf",
            retrieval_service.get_cache_key(doc),
        )

    if not cached_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not load indexed vectors from storage.",
        )

    chunks, vectors, _ = cached_data
    draft_cases = generate_draft_evaluation_dataset(
        chunks=chunks,
        document_id=document_id,
        document_filename=doc.metadata.filename or "document.pdf",
        max_cases=request.max_cases,
    )

    if not draft_cases:
        return {
            "document_id": document_id,
            "created_count": 0,
            "skipped_count": 0,
            "cases": [],
        }

    # Filter out existing queries
    all_saved_runs = state.eval_store.get_all_runs()
    existing_queries = {
        r.query_text.strip().lower()
        for r in all_saved_runs
        if r.document_id == document_id
    }

    pending_cases = [c for c in draft_cases if c.query_text.strip().lower() not in existing_queries]
    skipped_count = len(draft_cases) - len(pending_cases)

    # Batch retrieve evidence passages using existing document vectors
    created_count = 0
    if pending_cases:
        queries_to_embed = [c.query_text for c in pending_cases]
        batch_results = retrieval_service.retriever.retrieve_batch(
            queries=queries_to_embed,
            chunks=chunks,
            vectors=vectors,
            top_k=5,
            source_identifier=doc.metadata.filename or document_id,
        )

        for case, passages in zip(pending_cases, batch_results):
            if passages:
                state.eval_store.add_run(
                    document_id=document_id,
                    document_filename=doc.metadata.filename or "document.pdf",
                    query_text=case.query_text,
                    passages=passages,
                    query_intent=case.query_intent,
                    origin="synthetic_draft",
                    expected_chunk_id=case.expected_chunk_id,
                )
                created_count += 1

    return {
        "document_id": document_id,
        "created_count": created_count,
        "skipped_count": skipped_count,
        "cases": [
            {
                "query_text": c.query_text,
                "query_intent": c.query_intent,
                "section_heading": c.section_heading,
                "expected_chunk_id": c.expected_chunk_id,
            }
            for c in draft_cases
        ],
    }


@router.get(
    "/export",
    summary="Export evaluation dataset as CSV",
)
def export_evaluation_csv(
    state: AppState = Depends(get_app_state),
) -> Response:
    """Download the full evaluation dataset as a structured CSV file."""
    csv_data = state.eval_store.export_to_csv()
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="researchlens_evaluations.csv"'},
    )


@router.post(
    "/import",
    summary="Import or synchronize evaluation labels from CSV",
)
async def import_evaluation_csv(
    file: UploadFile = File(...),
    state: AppState = Depends(get_app_state),
) -> Dict[str, Any]:
    """Upload a CSV to synchronize updated relevance labels and import records."""
    content_bytes = await file.read(1_000_001)
    if len(content_bytes) > 1_000_000:
        raise HTTPException(413, "Evaluation CSV must be at most 1 MB")
    csv_text = content_bytes.decode("utf-8", errors="replace")
    updated_count, new_count = state.eval_store.import_from_csv(csv_text)

    return {
        "updated_labels_count": updated_count,
        "new_records_count": new_count,
        "message": f"Successfully synced {updated_count} label(s) and {new_count} new record(s).",
    }
