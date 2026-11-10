"""Public configuration status without loading local application data."""
from __future__ import annotations
import os
from fastapi import APIRouter
from src.api.schemas import SystemStatusResponse
router = APIRouter(prefix="/system", tags=["System"])

@router.get("/status", response_model=SystemStatusResponse)
def get_system_status() -> SystemStatusResponse:
    return SystemStatusResponse(status="ok", embedding_provider="jina",
        embedding_configured=bool(os.getenv("JINA_API_KEY")), embedding_model="jina-embeddings-v5-text-small",
        embedding_rate_limit="100 RPM / 100K TPM", voyage_configured=False, voyage_model="voyage-4-large",
        voyage_rate_limit="3 requests / rolling 60s", jina_configured=bool(os.getenv("JINA_API_KEY")),
        jina_model="jina-embeddings-v5-text-small", groq_configured=bool(os.getenv("GROQ_API_KEY")),
        groq_model="openai/gpt-oss-20b")
