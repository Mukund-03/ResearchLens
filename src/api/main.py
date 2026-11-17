"""ResearchLens FastAPI Backend Application Entry Point.

Provides layout-aware PDF reading, vector evidence retrieval, grounded answer synthesis,
and evaluation endpoints for scientific research papers.
"""

from __future__ import annotations

import logging
import os
from typing import Any, Dict

from src.cloud.settings import load_environment, frontend_origins, application_environment, Settings

load_environment()

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.api.routers.admin import router as admin_router
from src.api.routers.documents import router as documents_router
from src.api.routers.evaluation import router as evaluation_router
from src.api.routers.generation import router as generation_router
from src.api.routers.retrieval import router as retrieval_router
from src.api.routers.system import router as system_router
from src.api.auth import require_user
from src.cloud.limits import InputLimits
from src.api.routers.account import router as account_router
from src.cloud.database import DatabaseConfigurationError, DatabaseUnavailable
from src.cloud.runtime import get_runtime
from src.api.auth import init_auth_client, close_auth_client
from contextlib import asynccontextmanager

# Configure API logging
logging.basicConfig(level=logging.INFO)
from src.observability import configure_logging
from src.provider_policy import ProviderError
from src.observability import TelemetryStoreError
configure_logging()
logger = logging.getLogger("researchlens.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if application_environment() == 'production':
        Settings.from_env().require_api()
    init_auth_client()
    try:
        yield
    finally:
        await close_auth_client()
        if get_runtime.cache_info().currsize:
            runtime = get_runtime()
            runtime.figure_storage.close()
            runtime.db.close()
            get_runtime.cache_clear()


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
        docs_url=None if application_environment() == 'production' else '/docs',
        redoc_url=None if application_environment() == 'production' else '/redoc',
        openapi_url=None if application_environment() == 'production' else '/openapi.json',
        lifespan=lifespan,
    )

    # 1. CORS Middleware configuration
    # Supports both local Vite React dev server (port 5173) and production hosts
    from src.api.execution import FigureReadAdmission
    app.add_middleware(FigureReadAdmission)
    app.add_middleware(InputLimits)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=frontend_origins(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Retry-After", "Server-Timing"],
    )

    # 2. Defensive Exception Handlers (Never expose secrets or internal keys)
    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        content = ({'detail':exc.detail['message'],'code':exc.detail.get('code','request_failed')}
                   if isinstance(exc.detail,dict) and 'message' in exc.detail else {'detail':exc.detail})
        return JSONResponse(
            status_code=exc.status_code,
            content=content, headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def generic_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.error("Unhandled server exception on %s %s (%s)", request.method, request.url.path, type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An unexpected server error occurred during processing."},
        )

    @app.exception_handler(DatabaseConfigurationError)
    @app.exception_handler(DatabaseUnavailable)
    async def database_exception_handler(request: Request, exc: RuntimeError) -> JSONResponse:
        logger.error('Database request failed (%s)', type(exc).__name__)
        message = ('ResearchLens database connection is not configured correctly. Please contact the administrator.'
                   if isinstance(exc, DatabaseConfigurationError) else
                   'ResearchLens database service unavailable. Please retry shortly.')
        return JSONResponse(status_code=503, content={'detail': message})

    @app.exception_handler(ProviderError)
    async def provider_exception_handler(request: Request, exc: ProviderError) -> JSONResponse:
        code = exc.code
        status_code = 504 if code in ('deadline_exceeded','transport_timeout') else 429 if code=='rate_limited' else 502
        return JSONResponse(status_code=status_code, content={'detail':str(exc),'code':code},
                            headers={'Retry-After':'5'} if exc.retryable else None)

    @app.exception_handler(TelemetryStoreError)
    async def telemetry_exception_handler(request: Request, exc: TelemetryStoreError) -> JSONResponse:
        return JSONResponse(status_code=503,content={'detail':str(exc),'code':'telemetry_store_unavailable'})

    # 3. Mount Routers under /api
    app.include_router(system_router, prefix="/api")
    app.include_router(account_router, prefix="/api")
    app.include_router(documents_router, prefix="/api", dependencies=[Depends(require_user)])
    app.include_router(retrieval_router, prefix="/api", dependencies=[Depends(require_user)])
    app.include_router(generation_router, prefix="/api", dependencies=[Depends(require_user)])
    app.include_router(evaluation_router, prefix="/api", dependencies=[Depends(require_user)])
    app.include_router(admin_router, prefix="/api", dependencies=[Depends(require_user)])
    from src.api.routers.operations import router as operations_router
    app.include_router(operations_router, prefix="/api")

    # 4. Top-level health probe
    @app.get("/api/health", tags=["System"])
    async def health_check() -> Dict[str, str]:
        return {"status": "ok", "app": "ResearchLens", "version": "1.0.0"}

    @app.get('/api/ready', tags=['System'])
    def readiness_check() -> Dict[str, str]:
        """Read-only readiness checks the restricted connection, not just HTTP liveness."""
        with get_runtime().db.transaction() as conn:
            conn.execute('select 1')
        return {'status': 'ready'}

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("src.api.main:app", host="0.0.0.0", port=8000, reload=True)
