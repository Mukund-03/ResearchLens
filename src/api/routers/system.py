"""Admin-only configuration details; observed health is in operations."""
from __future__ import annotations
import os
from fastapi import APIRouter, Depends
from src.api.auth import verify_admin_access
from src.api.schemas import SystemStatusResponse
router = APIRouter(prefix="/system", tags=["System"])

@router.get("/status", response_model=SystemStatusResponse, dependencies=[Depends(verify_admin_access)])
def get_system_status() -> SystemStatusResponse:
    return SystemStatusResponse(status="ok", embedding_provider="jina",
        embedding_configured=bool(os.getenv("JINA_API_KEY")), embedding_model="jina-embeddings-v5-text-small",
        embedding_rate_limit="100 RPM / 100K TPM", jina_configured=bool(os.getenv("JINA_API_KEY")),
        jina_model="jina-embeddings-v5-text-small", groq_configured=bool(os.getenv("GROQ_API_KEY")),
        groq_model="openai/gpt-oss-20b")
