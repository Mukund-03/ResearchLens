"""Groq API usage tracking, prompt caching analytics, and persistence service.

Provides durable tracking of Groq LLM consumption, token metrics (prompt, completion,
cached tokens), request latencies, failure classifications, and model-specific cost estimates.
Strictly decoupled from generation and retrieval business logic; zero capture of sensitive
user queries or document text.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import tempfile
import threading
import uuid
from typing import Any, Dict, List, Optional, Tuple, Union

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ModelPricing:
    """Pricing configuration for a generative model in USD per 1 Million tokens."""

    input_cost_per_million: float
    output_cost_per_million: float
    cached_input_cost_per_million: Optional[float] = None

    def get_cached_input_cost(self) -> float:
        """Return cached input cost, defaulting to 50% discount if not explicitly set."""
        if self.cached_input_cost_per_million is not None:
            return self.cached_input_cost_per_million
        return self.input_cost_per_million * 0.5


# Default Groq model pricing per 1M tokens (USD)
# Based on Groq official pricing schedules with 50% discount on cached prompt tokens
DEFAULT_MODEL_PRICING: Dict[str, ModelPricing] = {
    "openai/gpt-oss-20b": ModelPricing(
        input_cost_per_million=0.075,
        output_cost_per_million=0.30,
        cached_input_cost_per_million=0.0375,
    ),
    "openai/gpt-oss-120b": ModelPricing(
        input_cost_per_million=0.15,
        output_cost_per_million=0.60,
        cached_input_cost_per_million=0.075,
    ),
    "openai/gpt-oss-safeguard-20b": ModelPricing(
        input_cost_per_million=0.075,
        output_cost_per_million=0.30,
        cached_input_cost_per_million=0.0375,
    ),
    "llama-3.3-70b-versatile": ModelPricing(
        input_cost_per_million=0.59,
        output_cost_per_million=0.79,
        cached_input_cost_per_million=0.295,
    ),
    "llama-3.1-8b-instant": ModelPricing(
        input_cost_per_million=0.05,
        output_cost_per_million=0.08,
        cached_input_cost_per_million=0.025,
    ),
}


def get_model_pricing(model: str) -> Optional[ModelPricing]:
    """Retrieve pricing definition for a model name or None if unconfigured."""
    if not model:
        return None
    # Direct match or case-insensitive match
    if model in DEFAULT_MODEL_PRICING:
        return DEFAULT_MODEL_PRICING[model]
    for key, pricing in DEFAULT_MODEL_PRICING.items():
        if key.lower() == model.lower():
            return pricing
    return None


def estimate_cost_usd(
    model: str,
    prompt_tokens: int,
    cached_tokens: int,
    completion_tokens: int,
) -> Optional[float]:
    """Calculate estimated API cost in USD based on model pricing.

    Returns None if pricing is unavailable for the model.
    """
    pricing = get_model_pricing(model)
    if not pricing:
        return None

    safe_prompt = max(0, int(prompt_tokens))
    safe_cached = min(safe_prompt, max(0, int(cached_tokens)))
    uncached_prompt = max(0, safe_prompt - safe_cached)
    safe_completion = max(0, int(completion_tokens))

    cost = (
        (uncached_prompt * pricing.input_cost_per_million)
        + (safe_cached * pricing.get_cached_input_cost())
        + (safe_completion * pricing.output_cost_per_million)
    ) / 1_000_000.0

    return round(cost, 8)


@dataclass
class UsageRecord:
    """Discrete usage record representing one LLM generation invocation.

    PostgreSQL + pgvector migration-ready: maps 1:1 to a relational table
    without JSON nesting or sensitive document/query content.
    """

    id: str
    timestamp: str  # ISO 8601 UTC
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cached_tokens: int
    latency_ms: float
    success: bool
    error_type: Optional[str] = None
    cost_estimate_usd: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        """Serialize usage record to dictionary."""
        return {
            "id": self.id,
            "timestamp": self.timestamp,
            "model": self.model,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "cached_tokens": self.cached_tokens,
            "latency_ms": round(self.latency_ms, 2),
            "success": self.success,
            "error_type": self.error_type,
            "cost_estimate_usd": self.cost_estimate_usd,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> UsageRecord:
        """Deserialize usage record from dictionary."""
        return cls(
            id=str(data.get("id", uuid.uuid4().hex[:16])),
            timestamp=str(data.get("timestamp", datetime.now(timezone.utc).isoformat())),
            model=str(data.get("model", "unknown")),
            prompt_tokens=int(data.get("prompt_tokens", 0)),
            completion_tokens=int(data.get("completion_tokens", 0)),
            total_tokens=int(data.get("total_tokens", 0)),
            cached_tokens=int(data.get("cached_tokens", 0)),
            latency_ms=float(data.get("latency_ms", 0.0)),
            success=bool(data.get("success", True)),
            error_type=data.get("error_type"),
            cost_estimate_usd=(
                float(data["cost_estimate_usd"])
                if data.get("cost_estimate_usd") is not None
                else None
            ),
        )


class UsageStore:
    """Thread-safe persistent repository for Groq API consumption and prompt caching analytics.

    Persists records to disk atomically in JSON format, supporting application restarts
    and providing aggregation functions for admin dashboard reporting.
    """

    def __init__(self, storage_dir: Optional[Union[str, Path]] = None) -> None:
        self.storage_dir = Path(storage_dir or "data/usage")
        self.storage_file = self.storage_dir / "usage.json"
        self._lock = threading.Lock()
        self._ensure_storage()

    def _ensure_storage(self) -> None:
        """Ensure storage directory and base file exist."""
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        if not self.storage_file.exists():
            with self._lock:
                if not self.storage_file.exists():
                    self._save_records_locked([])

    def _load_records_locked(self) -> List[UsageRecord]:
        """Read and parse records from storage file under lock."""
        try:
            with open(self.storage_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data,dict) or not isinstance(data.get('records'),list):
                raise ValueError('Invalid telemetry store')
            raw_records = data['records']
            if data.get('count') != len(raw_records) or any(not isinstance(r,dict) or not {'id','timestamp','model','success'}.issubset(r) for r in raw_records):
                raise ValueError('Invalid telemetry records')
            return [UsageRecord.from_dict(r) for r in raw_records]
        except Exception as exc:
            from src.observability import TelemetryStoreError
            logger.error('Usage persistence unavailable or corrupt')
            raise TelemetryStoreError() from None

    def _save_records_locked(self, records: List[UsageRecord]) -> None:
        """Atomically persist records to disk under lock."""
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": "1.0",
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "count": len(records),
            "records": [r.to_dict() for r in records],
        }

        tmp_fd, tmp_path = tempfile.mkstemp(
            dir=str(self.storage_dir), prefix="usage_", suffix=".tmp"
        )
        try:
            with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False)
            os.replace(tmp_path, str(self.storage_file))
        except Exception:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            raise

    def record_success(
        self,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int,
        cached_tokens: int,
        latency_ms: float,
    ) -> UsageRecord:
        """Record a successful Groq API generation call."""
        safe_prompt = max(0, int(prompt_tokens))
        safe_completion = max(0, int(completion_tokens))
        safe_total = max(safe_prompt + safe_completion, int(total_tokens))
        safe_cached = min(safe_prompt, max(0, int(cached_tokens)))

        cost = estimate_cost_usd(
            model=model,
            prompt_tokens=safe_prompt,
            cached_tokens=safe_cached,
            completion_tokens=safe_completion,
        )

        record = UsageRecord(
            id=uuid.uuid4().hex[:16],
            timestamp=datetime.now(timezone.utc).isoformat(),
            model=model or "unknown",
            prompt_tokens=safe_prompt,
            completion_tokens=safe_completion,
            total_tokens=safe_total,
            cached_tokens=safe_cached,
            latency_ms=max(0.0, float(latency_ms)),
            success=True,
            error_type=None,
            cost_estimate_usd=cost,
        )

        with self._lock:
            records = self._load_records_locked()
            records.append(record)
            self._save_records_locked(records)

        return record

    def record_failure(
        self,
        model: str,
        error_type: Optional[str],
        latency_ms: float,
    ) -> UsageRecord:
        """Record a failed Groq API generation attempt."""
        record = UsageRecord(
            id=uuid.uuid4().hex[:16],
            timestamp=datetime.now(timezone.utc).isoformat(),
            model=model or "unknown",
            prompt_tokens=0,
            completion_tokens=0,
            total_tokens=0,
            cached_tokens=0,
            latency_ms=max(0.0, float(latency_ms)),
            success=False,
            error_type=error_type or "UnknownError",
            cost_estimate_usd=0.0,
        )

        with self._lock:
            records = self._load_records_locked()
            records.append(record)
            self._save_records_locked(records)

        return record

    def get_all_records(self) -> List[UsageRecord]:
        """Return all persisted records in memory."""
        with self._lock:
            return self._load_records_locked()

    def clear_records(self) -> None:
        """Clear all stored usage records (primarily for testing fixtures)."""
        with self._lock:
            self._save_records_locked([])

    def get_overview(self) -> Dict[str, Any]:
        """Calculate aggregated usage metrics across all recorded requests."""
        records = self.get_all_records()
        total_requests = len(records)
        successful_requests = sum(1 for r in records if r.success)
        failed_requests = total_requests - successful_requests

        total_prompt = sum(r.prompt_tokens for r in records)
        total_completion = sum(r.completion_tokens for r in records)
        total_tokens = sum(r.total_tokens for r in records)
        total_cached = sum(r.cached_tokens for r in records)
        total_uncached = max(0, total_prompt - total_cached)

        cache_hit_rate = (
            round((total_cached / total_prompt) * 100.0, 2)
            if total_prompt > 0
            else 0.0
        )

        requests_with_hits = sum(1 for r in records if r.success and r.cached_tokens > 0)
        request_cache_hit_rate = (
            round((requests_with_hits / successful_requests) * 100.0, 2)
            if successful_requests > 0
            else 0.0
        )

        costs = [r.cost_estimate_usd for r in records if r.cost_estimate_usd is not None]
        estimated_cost_usd = round(sum(costs), 6) if costs else None
        pricing_available = bool(costs or total_requests == 0)

        latencies = [r.latency_ms for r in records if r.latency_ms > 0]
        avg_latency_ms = round(sum(latencies) / len(latencies), 1) if latencies else 0.0

        return {
            "total_requests": total_requests,
            "successful_requests": successful_requests,
            "failed_requests": failed_requests,
            "total_prompt_tokens": total_prompt,
            "total_completion_tokens": total_completion,
            "total_tokens": total_tokens,
            "total_cached_tokens": total_cached,
            "total_uncached_tokens": total_uncached,
            "cache_hit_rate": cache_hit_rate,
            "requests_with_cache_hits": requests_with_hits,
            "request_cache_hit_rate": request_cache_hit_rate,
            "estimated_cost_usd": estimated_cost_usd,
            "pricing_available": pricing_available,
            "average_latency_ms": avg_latency_ms,
        }

    def get_cache_stats(self) -> Dict[str, Any]:
        """Aggregate prompt caching effectiveness metrics and time-series hits."""
        records = self.get_all_records()
        total_requests = len(records)
        successful_requests = sum(1 for r in records if r.success)
        total_prompt = sum(r.prompt_tokens for r in records)
        total_cached = sum(r.cached_tokens for r in records)
        total_uncached = max(0, total_prompt - total_cached)

        requests_with_hits = sum(1 for r in records if r.success and r.cached_tokens > 0)
        cache_hit_rate = (
            round((total_cached / total_prompt) * 100.0, 2)
            if total_prompt > 0
            else 0.0
        )
        request_hit_rate = (
            round((requests_with_hits / successful_requests) * 100.0, 2)
            if successful_requests > 0
            else 0.0
        )

        # Aggregate cache hits over time (daily buckets)
        timeline_buckets: Dict[str, Dict[str, Any]] = {}
        for r in records:
            if not r.success:
                continue
            date_key = r.timestamp[:10] if len(r.timestamp) >= 10 else "unknown"
            if date_key not in timeline_buckets:
                timeline_buckets[date_key] = {
                    "date": date_key,
                    "requests": 0,
                    "prompt_tokens": 0,
                    "cached_tokens": 0,
                    "requests_with_hits": 0,
                }
            timeline_buckets[date_key]["requests"] += 1
            timeline_buckets[date_key]["prompt_tokens"] += r.prompt_tokens
            timeline_buckets[date_key]["cached_tokens"] += r.cached_tokens
            if r.cached_tokens > 0:
                timeline_buckets[date_key]["requests_with_hits"] += 1

        timeline = []
        for d in sorted(timeline_buckets.keys()):
            b = timeline_buckets[d]
            prompt = b["prompt_tokens"]
            cached = b["cached_tokens"]
            rate = round((cached / prompt) * 100.0, 2) if prompt > 0 else 0.0
            timeline.append({
                "date": b["date"],
                "requests": b["requests"],
                "prompt_tokens": prompt,
                "cached_tokens": cached,
                "uncached_tokens": max(0, prompt - cached),
                "cache_hit_rate": rate,
                "requests_with_hits": b["requests_with_hits"],
            })

        return {
            "total_requests": total_requests,
            "requests_with_cache_hits": requests_with_hits,
            "total_prompt_tokens": total_prompt,
            "total_cached_tokens": total_cached,
            "total_uncached_tokens": total_uncached,
            "cache_hit_rate": cache_hit_rate,
            "request_cache_hit_rate": request_hit_rate,
            "timeline": timeline,
        }

    def get_model_stats(self) -> List[Dict[str, Any]]:
        """Calculate per-model usage distributions and metrics."""
        records = self.get_all_records()
        model_groups: Dict[str, List[UsageRecord]] = {}
        for r in records:
            m = r.model or "unknown"
            if m not in model_groups:
                model_groups[m] = []
            model_groups[m].append(r)

        stats: List[Dict[str, Any]] = []
        for model_name, m_records in model_groups.items():
            req_count = len(m_records)
            success_count = sum(1 for r in m_records if r.success)
            fail_count = req_count - success_count
            prompt_tokens = sum(r.prompt_tokens for r in m_records)
            completion_tokens = sum(r.completion_tokens for r in m_records)
            total_tokens = sum(r.total_tokens for r in m_records)
            cached_tokens = sum(r.cached_tokens for r in m_records)
            cache_rate = (
                round((cached_tokens / prompt_tokens) * 100.0, 2)
                if prompt_tokens > 0
                else 0.0
            )

            costs = [r.cost_estimate_usd for r in m_records if r.cost_estimate_usd is not None]
            est_cost = round(sum(costs), 6) if costs else None

            lats = [r.latency_ms for r in m_records if r.latency_ms > 0]
            avg_lat = round(sum(lats) / len(lats), 1) if lats else 0.0

            stats.append({
                "model": model_name,
                "requests": req_count,
                "successful_requests": success_count,
                "failed_requests": fail_count,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": total_tokens,
                "cached_tokens": cached_tokens,
                "cache_hit_rate": cache_rate,
                "estimated_cost_usd": est_cost,
                "average_latency_ms": avg_lat,
            })

        # Sort by total requests descending
        stats.sort(key=lambda s: s["requests"], reverse=True)
        return stats

    def get_history(
        self,
        page: int = 1,
        page_size: int = 20,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        model: Optional[str] = None,
        status: Optional[str] = None,
    ) -> Tuple[List[UsageRecord], int]:
        """Query paginated usage history with optional date, model, and status filtering."""
        records = self.get_all_records()

        filtered: List[UsageRecord] = []
        for r in records:
            # Model filter
            if model and model.strip() and model.strip().lower() != "all":
                if r.model.lower() != model.strip().lower():
                    continue

            # Status filter
            if status and status.strip() and status.strip().lower() != "all":
                st = status.strip().lower()
                if st == "success" and not r.success:
                    continue
                elif st in ("error", "failed") and r.success:
                    continue

            # Date filtering (ISO string comparison works cleanly for YYYY-MM-DD...)
            if start_date and start_date.strip():
                if r.timestamp < start_date.strip():
                    continue
            if end_date and end_date.strip():
                # Allow date-only string e.g. "2026-11-06" to match entire day by suffixing
                end_str = end_date.strip()
                if len(end_str) == 10:
                    end_str = f"{end_str}T23:59:59.999999Z"
                if r.timestamp > end_str:
                    continue

            filtered.append(r)

        # Newest records first
        filtered.sort(key=lambda r: r.timestamp, reverse=True)

        total_records = len(filtered)
        p = max(1, page)
        ps = max(1, min(100, page_size))
        start_idx = (p - 1) * ps
        end_idx = start_idx + ps

        paged_records = filtered[start_idx:end_idx]
        return paged_records, total_records
