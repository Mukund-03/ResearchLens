"""Admin API router for Groq LLM consumption, token analytics, and prompt caching metrics."""

from __future__ import annotations

import math
from typing import Optional

from fastapi import APIRouter, Depends, Query, status

from src.api.auth import Principal, verify_admin_access
from src.api.schemas import (
    CacheStatsResponse,
    CacheTimelineItem,
    ModelStatItem,
    ModelUsageResponse,
    UsageHistoryResponse,
    UsageOverviewResponse,
    UsageRecordSchema,
)
from src.api.state import AppState, get_app_state
from src.api.execution import bounded

router = APIRouter(
    prefix="/admin/usage",
    tags=["Admin - Usage Analytics"],
    dependencies=[Depends(verify_admin_access)],
)


@router.get(
    "/overview",
    response_model=UsageOverviewResponse,
    summary="Get aggregated Groq consumption, token metrics, and cache efficiency",
)
@bounded("evaluation")
def get_usage_overview(
    state: AppState = Depends(get_app_state),
    principal: Principal = Depends(verify_admin_access),
) -> UsageOverviewResponse:
    """Retrieve high-level overview metrics across all recorded LLM operations."""
    data = state.usage_store.get_overview()
    return UsageOverviewResponse(**data)


@router.get(
    "/cache",
    response_model=CacheStatsResponse,
    summary="Get prompt caching hit rates, cached vs uncached tokens, and timeline",
)
@bounded("evaluation")
def get_cache_stats(
    state: AppState = Depends(get_app_state),
    principal: Principal = Depends(verify_admin_access),
) -> CacheStatsResponse:
    """Retrieve prompt caching performance breakdown and daily timeline."""
    data = state.usage_store.get_cache_stats()
    timeline_items = [CacheTimelineItem(**item) for item in data.get("timeline", [])]
    return CacheStatsResponse(
        total_requests=data["total_requests"],
        requests_with_cache_hits=data["requests_with_cache_hits"],
        total_prompt_tokens=data["total_prompt_tokens"],
        total_cached_tokens=data["total_cached_tokens"],
        total_uncached_tokens=data["total_uncached_tokens"],
        cache_hit_rate=data["cache_hit_rate"],
        request_cache_hit_rate=data["request_cache_hit_rate"],
        timeline=timeline_items,
    )


@router.get(
    "/models",
    response_model=ModelUsageResponse,
    summary="Get per-model token consumption, request counts, and cost estimates",
)
@bounded("evaluation")
def get_model_usage(
    state: AppState = Depends(get_app_state),
    principal: Principal = Depends(verify_admin_access),
) -> ModelUsageResponse:
    """Retrieve per-model utilization, prompt/completion breakdown, and cache rates."""
    items = state.usage_store.get_model_stats()
    return ModelUsageResponse(models=[ModelStatItem(**item) for item in items])


@router.get(
    "/history",
    response_model=UsageHistoryResponse,
    summary="Get paginated Groq generation history with date, model, and status filtering",
)
@bounded("evaluation")
def get_usage_history(
    page: int = Query(default=1, ge=1, description="Page number starting at 1"),
    page_size: int = Query(default=20, ge=1, le=100, description="Records per page (max 100)"),
    start_date: Optional[str] = Query(default=None, description="ISO date lower bound (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(default=None, description="ISO date upper bound (YYYY-MM-DD)"),
    model: Optional[str] = Query(default=None, description="Filter by model name"),
    status: Optional[str] = Query(default=None, description="Filter by status ('all', 'success', 'error')"),
    state: AppState = Depends(get_app_state),
    principal: Principal = Depends(verify_admin_access),
) -> UsageHistoryResponse:
    """Retrieve paginated individual LLM request records with token and latency metrics."""
    records, total_count = state.usage_store.get_history(
        page=page,
        page_size=page_size,
        start_date=start_date,
        end_date=end_date,
        model=model,
        status=status,
    )

    total_pages = math.ceil(total_count / page_size) if total_count > 0 else 1
    schemas = [UsageRecordSchema(**r.to_dict()) for r in records]

    return UsageHistoryResponse(
        page=page,
        page_size=page_size,
        total_records=total_count,
        total_pages=total_pages,
        records=schemas,
    )
