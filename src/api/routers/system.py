"""System status and configuration API router."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from src.api.schemas import SystemStatusResponse
from src.api.state import AppState, get_app_state

router = APIRouter(prefix="/system", tags=["System"])


@router.get("/status", response_model=SystemStatusResponse)
async def get_system_status(state: AppState = Depends(get_app_state)) -> SystemStatusResponse:
    """Get system health and configuration status without exposing credentials."""
    emb_service = state.get_embedding_service()
    gen_service = state.get_generation_service()

    model_name = emb_service.get_model_name()
    is_jina = "jina" in model_name.lower()
    provider_name = "jina" if is_jina else "voyage"
    rate_limit_str = "100 RPM / 100K TPM" if is_jina else "3 requests / rolling 60s"

    return SystemStatusResponse(
        status="ok",
        embedding_provider=provider_name,
        embedding_configured=emb_service.is_configured(),
        embedding_model=model_name,
        embedding_rate_limit=rate_limit_str,
        # Backward-compatibility mappings
        voyage_configured=False,
        voyage_model="voyage-4-large",
        voyage_rate_limit="3 requests / rolling 60s",
        jina_configured=emb_service.is_configured() if is_jina else False,
        jina_model=model_name,
        groq_configured=gen_service.is_configured(),
        groq_model=gen_service.model,
    )
