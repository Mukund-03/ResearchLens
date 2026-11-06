"""ResearchLens FastAPI Backend Application Entry Point.

Provides layout-aware PDF reading, vector evidence retrieval, grounded answer synthesis,
and evaluation endpoints for scientific research papers.
"""

from __future__ import annotations

import logging
import os
from typing import Any, Dict

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.api.routers.admin import router as admin_router
from src.api.routers.documents import router as documents_router
from src.api.routers.evaluation import router as evaluation_router
from src.api.routers.generation import router as generation_router
from src.api.routers.retrieval import router as retrieval_router
from src.api.routers.system import router as system_router
from src.api.state import get_app_state

# Configure API logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("researchlens.api")


def create_app() -> FastAPI:
    """Factory creating and configuring the ResearchLens FastAPI application."""
    app = FastAPI(
        title="ResearchLens API",
        version="1.0.0",
        description=(
            "ResearchLens backend API: high-fidelity layout-aware PDF analysis, "
            "semantic evidence retrieval, grounded RAG synthesis with verified citations, "
            "and durable evaluation persistence."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
    )

    # 1. CORS Middleware configuration
    # Supports both local Vite React dev server (port 5173) and production hosts
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "*",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # 2. Defensive Exception Handlers (Never expose secrets or internal keys)
    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
        )

    @app.exception_handler(Exception)
    async def generic_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception on %s %s: %s", request.method, request.url.path, exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An unexpected server error occurred during processing."},
        )

    # 3. Mount Routers under /api
    app.include_router(system_router, prefix="/api")
    app.include_router(documents_router, prefix="/api")
    app.include_router(retrieval_router, prefix="/api")
    app.include_router(generation_router, prefix="/api")
    app.include_router(evaluation_router, prefix="/api")
    app.include_router(admin_router, prefix="/api")

    # 4. Top-level health probe
    @app.get("/api/health", tags=["System"])
    async def health_check() -> Dict[str, str]:
        return {"status": "ok", "app": "ResearchLens", "version": "1.0.0"}

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("src.api.main:app", host="0.0.0.0", port=8000, reload=True)
