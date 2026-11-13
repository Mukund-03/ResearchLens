"""Grounded answer generation (RAG synthesis) API router."""

from __future__ import annotations

import asyncio
from fastapi import APIRouter, Depends, HTTPException, status

from src.api.schemas import SynthesisRequest, SynthesisResponse
from src.api.state import AppState, get_app_state
from src.api.execution import bounded
from src.provider_policy import ProviderError
from src.generation import (
    DEFAULT_GROQ_MODEL,
    GenerationError,
    GenerationService,
    GroqAPIKeyMissingError,
    GroqAuthenticationError,
    GroqConnectionError,
    GroqModelNotFoundError,
    GroqRateLimitError,
)

router = APIRouter(prefix="/generation", tags=["Generation"])


@router.post(
    "/{document_id}/synthesis",
    response_model=SynthesisResponse,
    summary="Generate grounded answer for a research question with verified citations",
)
@bounded("generation")
def synthesize_answer(
    document_id: str,
    request: SynthesisRequest,
    state: AppState = Depends(get_app_state),
) -> SynthesisResponse:
    """Generate a strictly grounded answer to a scientific question citing retrieved passages."""
    clean_question = request.question.strip()
    if not clean_question:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Question cannot be empty.",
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
        from src.retrieval import SemanticRetrievalService
        retrieval_service = SemanticRetrievalService(
            embedding_service=emb_service,
            vector_store=state.vector_store,
        )
        doc_record.retrieval_service = retrieval_service

    if not retrieval_service.is_document_ready(doc):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Document '{doc.metadata.filename}' is not ready for retrieval yet. Please wait until indexing completes.",
        )

    gen_service = state.get_generation_service()
    if not gen_service.is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Groq AI is not configured. Please set GROQ_API_KEY on the backend to enable answer synthesis.",
        )

    if request.model and request.model != DEFAULT_GROQ_MODEL:
        raise HTTPException(400, "Only the configured generation model is available")
    # Preserve existing temperature behaviour within validated bounds.
    custom_gen_service = gen_service
    if (request.model and request.model != gen_service.model) or (request.temperature is not None and request.temperature != gen_service.temperature):
        custom_gen_service = GenerationService(
            api_key=gen_service.api_key,
            model=request.model or gen_service.model or DEFAULT_GROQ_MODEL,
            temperature=request.temperature if request.temperature is not None else gen_service.temperature,
            client=gen_service._get_client(),
            usage_store=state.usage_store,
        )

    try:
        generated_answer = custom_gen_service.ask_document(
            question=clean_question,
            doc=doc,
            retrieval_service=retrieval_service,
            top_k=request.top_k,
        )
    except ProviderError:
        raise
    except GroqAPIKeyMissingError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except GroqAuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )
    except GroqRateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        )
    except GroqModelNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        )
    except GroqConnectionError as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=str(exc),
        )
    except GenerationError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={'message':str(exc),'code':exc.code},
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Grounded synthesis failed. Please retry.",
        )

    generated_answer.validate_citations()
    return SynthesisResponse(
        question=generated_answer.question,
        answer_text=generated_answer.answer_text,
        citations=[c.to_dict() for c in generated_answer.citations],
        invalid_citations=generated_answer.invalid_citations,
        model=generated_answer.model,
        is_insufficient_evidence=generated_answer.is_insufficient_evidence,
        finish_reason=generated_answer.finish_reason,
        retrieved_passages=[p.to_dict() for p in generated_answer.retrieved_passages],
        outcome=generated_answer.outcome,
        evidence_diagnostics=generated_answer.evidence_diagnostics,
    )
