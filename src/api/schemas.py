"""Pydantic schemas for the ResearchLens FastAPI backend."""

from __future__ import annotations

from typing import Any, List, Optional
from pydantic import BaseModel, Field


# -------------------------------------------------------------------------
# System Schemas
# -------------------------------------------------------------------------
class SystemStatusResponse(BaseModel):
    """System health and credential status without exposing sensitive keys."""
    status: str = "ok"
    embedding_provider: str = "jina"
    embedding_configured: bool = False
    embedding_model: str = "jina-embeddings-v5-text-small"
    embedding_rate_limit: str = "100 RPM / 100K TPM"
    # Backward-compatible fields
    voyage_configured: bool = False
    voyage_model: str = "jina-embeddings-v5-text-small"
    voyage_rate_limit: str = "100 RPM / 100K TPM"
    jina_configured: bool = False
    jina_model: str = "jina-embeddings-v5-text-small"
    groq_configured: bool
    groq_model: str = "openai/gpt-oss-20b"


# -------------------------------------------------------------------------
# Document Schemas
# -------------------------------------------------------------------------
class DocumentUploadResponse(BaseModel):
    """Response returned immediately upon document upload."""
    document_id: str
    task_id: str
    filename: str
    status: str
    message: str


class ProgressStatusResponse(BaseModel):
    """Document processing task progress status."""
    task_id: str
    document_id: str
    stage: int
    total_stages: int = 5
    stage_name: str
    progress: float = Field(ge=0.0, le=1.0)
    status: str  # "pending", "processing", "ready", "error"
    error: Optional[str] = None
    details: Optional[str] = None


class OutlineItem(BaseModel):
    """Item representing a section heading in the document outline."""
    element_id: str
    text: str
    level: int
    page_no: Optional[int] = None


class DocumentOutlineResponse(BaseModel):
    """Document hierarchical outline."""
    document_id: str
    outline: List[OutlineItem]


class TableItem(BaseModel):
    """Structured representation of a document table."""
    element_id: str
    page_no: Optional[int] = None
    caption: Optional[str] = None
    markdown: str
    columns: List[str] = Field(default_factory=list)
    rows: List[List[Any]] = Field(default_factory=list)


class TablesResponse(BaseModel):
    """Extracted tables from the document."""
    document_id: str
    count: int
    tables: List[TableItem]


class FigureItem(BaseModel):
    """Extracted figure/picture from the document."""
    element_id: str
    page_no: Optional[int] = None
    caption: Optional[str] = None
    has_image: bool = False
    image_url: Optional[str] = None


class FiguresResponse(BaseModel):
    """Extracted figures from the document."""
    document_id: str
    count: int
    figures: List[FigureItem]


class DocumentDetailResponse(BaseModel):
    """Complete structured document detail."""
    document_id: str
    active_revision_id: Optional[str] = None
    metadata: dict[str, Any]
    element_count: int
    page_count: int
    table_count: int
    figure_count: int
    elements: List[dict[str, Any]]


class ExportResponse(BaseModel):
    """Exported document representation in requested format."""
    document_id: str
    filename: str
    format: str
    content: str


# -------------------------------------------------------------------------
# Retrieval Schemas
# -------------------------------------------------------------------------
class RetrievalStatusResponse(BaseModel):
    """Indexing status of document in vector store."""
    document_id: str
    is_indexed: bool
    total_chunks: int = 0
    indexed_chunks: int = 0
    cache_key: Optional[str] = None


class SearchRequest(BaseModel):
    """Evidence search request."""
    query: str = Field(min_length=1, max_length=4000)
    top_k: int = Field(default=5, ge=1, le=20)
    ranking_config: Optional[dict[str, Any]] = None


class SearchResponse(BaseModel):
    """Retrieved evidence passages response."""
    document_id: str
    query: str
    query_intent: str
    total_results: int
    results: List[dict[str, Any]]


# -------------------------------------------------------------------------
# Generation (RAG Synthesis) Schemas
# -------------------------------------------------------------------------
class SynthesisRequest(BaseModel):
    """Research question synthesis request."""
    question: str = Field(min_length=1, max_length=4000)
    top_k: int = Field(default=5, ge=1, le=20)
    model: Optional[str] = None
    temperature: Optional[float] = Field(default=0.1, ge=0.0, le=1.0)


class SynthesisResponse(BaseModel):
    """Grounded answer generation response with verified citations."""
    question: str
    answer_text: str
    citations: List[dict[str, Any]]
    invalid_citations: List[str] = Field(default_factory=list)
    model: str
    is_insufficient_evidence: bool = False
    finish_reason: Optional[str] = None
    retrieved_passages: List[dict[str, Any]] = Field(default_factory=list)
    outcome: str = "answered"
    evidence_diagnostics: dict[str, Any] = Field(default_factory=dict)


# -------------------------------------------------------------------------
# Evaluation Schemas
# -------------------------------------------------------------------------
class LabelUpdateRequest(BaseModel):
    """Update relevance label for an evaluation record."""
    relevance_label: Optional[int] = Field(
        default=None, ge=0, le=2, strict=True,
        description="2 = Directly Relevant, 1 = Partially Relevant, 0 = Irrelevant, null = Unlabeled"
    )


class EvaluationRecordResponse(BaseModel):
    """Single evaluation record."""
    record: dict[str, Any]


class EvaluationRunResponse(BaseModel):
    """Evaluation query run."""
    run: dict[str, Any]


class EvaluationMetricsResponse(BaseModel):
    """Evaluation benchmark metrics."""
    total_runs: int
    total_records: int
    labeled_records: int
    precision_at_k: dict[str, Optional[float]]
    mrr: Optional[float]
    ndcg_judged_candidates_at_k: dict[str, Optional[float]]
    judgment_coverage: float
    complete_runs: int
    incomplete_runs: int


class DraftDatasetRequest(BaseModel):
    """Request to generate draft evaluation cases from chunks."""
    max_cases: int = Field(default=10, ge=1, le=50)


# -------------------------------------------------------------------------
# Admin Usage Analytics Schemas
# -------------------------------------------------------------------------
class UsageRecordSchema(BaseModel):
    """Individual Groq API invocation usage record."""
    id: str
    timestamp: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cached_tokens: int
    latency_ms: float
    success: bool
    error_type: Optional[str] = None
    cost_estimate_usd: Optional[float] = None


class UsageOverviewResponse(BaseModel):
    """Aggregated Groq usage metrics for admin dashboard."""
    total_requests: int
    successful_requests: int
    failed_requests: int
    total_prompt_tokens: int
    total_completion_tokens: int
    total_tokens: int
    total_cached_tokens: int
    total_uncached_tokens: int
    cache_hit_rate: float
    requests_with_cache_hits: int
    request_cache_hit_rate: float
    estimated_cost_usd: Optional[float] = None
    pricing_available: bool = True
    average_latency_ms: float = 0.0


class CacheTimelineItem(BaseModel):
    """Time-bucketed cache performance item."""
    date: str
    requests: int
    prompt_tokens: int
    cached_tokens: int
    uncached_tokens: int
    cache_hit_rate: float
    requests_with_hits: int


class CacheStatsResponse(BaseModel):
    """Prompt caching performance and efficiency statistics."""
    total_requests: int
    requests_with_cache_hits: int
    total_prompt_tokens: int
    total_cached_tokens: int
    total_uncached_tokens: int
    cache_hit_rate: float
    request_cache_hit_rate: float
    timeline: List[CacheTimelineItem] = Field(default_factory=list)


class ModelStatItem(BaseModel):
    """Per-model token consumption and request statistics."""
    model: str
    requests: int
    successful_requests: int
    failed_requests: int
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cached_tokens: int
    cache_hit_rate: float
    estimated_cost_usd: Optional[float] = None
    average_latency_ms: float = 0.0


class ModelUsageResponse(BaseModel):
    """List of per-model statistics."""
    models: List[ModelStatItem] = Field(default_factory=list)


class UsageHistoryResponse(BaseModel):
    """Paginated usage records history."""
    page: int
    page_size: int
    total_records: int
    total_pages: int
    records: List[UsageRecordSchema] = Field(default_factory=list)

