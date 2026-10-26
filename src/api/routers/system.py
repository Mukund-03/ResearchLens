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

    return SystemStatusResponse(
        status="ok",
        voyage_configured=emb_service.is_configured(),
        voyage_model=emb_service.get_model_name(),
        voyage_rate_limit="3 requests / rolling 60s",
        groq_configured=gen_service.is_configured(),
        groq_model=gen_service.model,
    )
