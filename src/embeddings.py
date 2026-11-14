"""Embedding service integration for ResearchLens.

Provides 1024-dimensional semantic embeddings exclusively through Jina AI
(jina-embeddings-v5-text-small), respecting batch limits, handling rate limits,
pacing requests over rolling windows, and securing credentials.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
from src.validation import validate_vectors
from src.provider_policy import (BudgetTransport, ProviderError, current_budget,
    operation_budget, call_with_retry, status_failure, transport_timeout)
import os
import threading
import time
from abc import ABC, abstractmethod
from typing import Callable, Optional

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import httpx
import numpy as np

logger = logging.getLogger(__name__)


def estimate_token_count_safe(text: str) -> int:
    """Conservatively estimate token count for batching to ensure we stay under API limits.

    Using ~4 characters per token heuristic provides a safe estimate for text without over-counting.
    """
    if not text:
        return 0
    return max(1, len(text) // 4 + 1)


@dataclass
class RateLimitConfig:
    """Configurable rate limiting and batch token budgeting.

    Defaults align with the Jina AI limits (100 RPM and 100K TPM).
    """

    requests_per_minute: int = 100
    tokens_per_minute: int = 100000
    max_batch_tokens: int = 30000
    max_batch_inputs: int = 1000
    safety_margin_tokens: int = 2000  # Effective TPM = 98000
    max_retries: int = 3
    backoff_factor: float = 1.5


class RollingWindowRateLimiter:
    """Thread-safe rolling-window rate limiter enforcing both RPM and TPM budgets."""

    def __init__(self, config: Optional[RateLimitConfig] = None) -> None:
        self.config = config or RateLimitConfig()
        self._history: list[tuple[float, int]] = []  # (timestamp, token_count)
        self._blocked_until: float = 0.0
        self._lock = threading.Lock()

    def record_retry_after(self, seconds: float) -> None:
        """Enforce external Retry-After delay (e.g. from HTTP 429 response)."""
        with self._lock:
            self._blocked_until = max(self._blocked_until, time.time() + max(0.0, seconds))

    def get_effective_tpm(self) -> int:
        return max(100, self.config.tokens_per_minute - self.config.safety_margin_tokens)

    def acquire(
        self,
        tokens: int,
        wait_callback: Optional[Callable[[float, str], None]] = None,
    ) -> float:
        """Pace requests to guarantee strictly staying within RPM and TPM limits.

        Returns the total sleep duration in seconds.
        """
        total_slept = 0.0
        effective_tpm = self.get_effective_tpm()

        while True:
            wait_time = 0.0
            reason = ""

            with self._lock:
                now = time.time()

                # 1. Check if explicitly blocked by a Retry-After header
                if now < self._blocked_until:
                    wait_time = self._blocked_until - now
                    reason = (
                        f"External Retry-After active: waiting {wait_time:.1f}s "
                        f"before issuing next request."
                    )
                else:
                    # 2. Prune requests older than 60 seconds
                    cutoff = now - 60.0
                    self._history = [(ts, tok) for ts, tok in self._history if ts > cutoff]

                    # 3. Check Requests Per Minute (RPM)
                    if len(self._history) >= self.config.requests_per_minute:
                        oldest_ts = self._history[0][0]
                        wait_time = max(0.01, (oldest_ts + 60.0) - now + 0.01)
                        reason = (
                            f"Rate limit pacing ({self.config.requests_per_minute} RPM limit): "
                            f"waiting {wait_time:.1f}s for request window slot."
                        )
                    # 4. Check Tokens Per Minute (TPM)
                    else:
                        current_tokens = sum(tok for _, tok in self._history)
                        if (current_tokens + tokens) > effective_tpm and self._history:
                            needed_to_drop = (current_tokens + tokens) - effective_tpm
                            dropped = 0
                            oldest_ts_needed = now
                            for ts, tok in self._history:
                                dropped += tok
                                oldest_ts_needed = ts
                                if dropped >= needed_to_drop:
                                    break
                            wait_time = max(0.01, (oldest_ts_needed + 60.0) - now + 0.01)
                            reason = (
                                f"Token budget pacing ({self.config.tokens_per_minute} TPM limit): "
                                f"current window={current_tokens}, requested={tokens}. "
                                f"Waiting {wait_time:.1f}s for capacity."
                            )
                        else:
                            # Both RPM and TPM satisfied!
                            self._history.append((now, tokens))
                            return total_slept

            if wait_time > 0.0:
                if wait_callback:
                    wait_callback(wait_time, reason)
                logger.info(reason)
                budget = current_budget.get()
                if budget is not None:
                    budget.sleep(wait_time)
                else:
                    time.sleep(wait_time)
                total_slept += wait_time

                # If time.sleep was mocked or returned early without sleeping wait_time
                post_now = time.time()
                if current_budget.get() is None and (post_now - now) < (wait_time * 0.5):
                    with self._lock:
                        self._history = [(ts - wait_time, tok) for ts, tok in self._history]

    def reset(self) -> None:
        """Clear limiter history and unblock immediately (for testing)."""
        with self._lock:
            self._history.clear()
            self._blocked_until = 0.0


# Module-level centralized rolling-window rate limiter ensuring all service instances
# share the configured Jina RPM / TPM window within the process.
_GLOBAL_RATE_LIMITER: Optional[RollingWindowRateLimiter] = None
_GLOBAL_RATE_LIMITER_LOCK = threading.Lock()


def get_global_rate_limiter(config: Optional[RateLimitConfig] = None) -> RollingWindowRateLimiter:
    """Return the thread-safe global rolling-window rate limiter singleton."""
    global _GLOBAL_RATE_LIMITER
    with _GLOBAL_RATE_LIMITER_LOCK:
        if _GLOBAL_RATE_LIMITER is None:
            _GLOBAL_RATE_LIMITER = RollingWindowRateLimiter(config or RateLimitConfig())
        return _GLOBAL_RATE_LIMITER


def reset_global_rate_limiter() -> None:
    """Reset the global rate limiter (for test suites)."""
    global _GLOBAL_RATE_LIMITER
    with _GLOBAL_RATE_LIMITER_LOCK:
        if _GLOBAL_RATE_LIMITER is not None:
            _GLOBAL_RATE_LIMITER.reset()


class EmbeddingService(ABC):
    """Abstract interface for text embedding models."""

    @abstractmethod
    def embed_documents(
        self,
        texts: list[str],
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        wait_callback: Optional[Callable[[float, str], None]] = None,
    ) -> list[list[float]]:
        """Generate embeddings for a list of document chunks."""
        pass

    @abstractmethod
    def embed_query(
        self,
        query: str,
        wait_callback: Optional[Callable[[float, str], None]] = None,
    ) -> list[float]:
        """Generate embedding vector for a single search query."""
        pass

    def embed_queries(
        self,
        queries: list[str],
        wait_callback: Optional[Callable[[float, str], None]] = None,
    ) -> list[list[float]]:
        """Generate embedding vectors for multiple queries, preferring batched API requests."""
        return [self.embed_query(q, wait_callback=wait_callback) for q in queries]

    @abstractmethod
    def get_model_name(self) -> str:
        """Return the embedding model identifier."""
        pass

    @abstractmethod
    def get_output_dimension(self) -> int:
        """Return the dimension of generated embedding vectors."""
        pass


class JinaEmbeddingService(EmbeddingService):
    """Official Jina AI embeddings client using the synchronous /v1/embeddings endpoint.

    Employs jina-embeddings-v5-text-small at 1024 dimensions, configuring asymmetric task
    parameters ('retrieval.passage' for documents, 'retrieval.query' for queries),
    token-aware batch budgeting, centralized rolling-window rate-limiting, Retry-After compliance,
    and API key security.
    """

    DEFAULT_MODEL = "jina-embeddings-v5-text-small"
    DEFAULT_DIMENSION = 1024
    DEFAULT_ENDPOINT = "https://api.jina.ai/v1/embeddings"

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = DEFAULT_MODEL,
        output_dimension: int = DEFAULT_DIMENSION,
        endpoint: str = DEFAULT_ENDPOINT,
        max_retries: int = 3,
        backoff_factor: float = 1.5,
        timeout: float = 15.0,
        operation_timeout: float = 90.0,
        rate_limit_config: Optional[RateLimitConfig] = None,
        rate_limiter: Optional[RollingWindowRateLimiter] = None,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        self.model = model
        self.output_dimension = output_dimension
        self.endpoint = endpoint
        self.max_retries = max_retries
        self.backoff_factor = backoff_factor
        self.timeout = timeout
        self.operation_timeout = operation_timeout

        # Jina AI limits: 100 RPM, 100,000 TPM, up to 30,000 tokens per batch
        self.rate_config = rate_limit_config or RateLimitConfig(
            requests_per_minute=100,
            tokens_per_minute=100000,
            max_batch_tokens=30000,
            max_batch_inputs=1000,
            safety_margin_tokens=2000,
            max_retries=max_retries,
            backoff_factor=backoff_factor,
        )
        self.rate_limiter = rate_limiter or get_global_rate_limiter(self.rate_config)

        resolved_key = api_key or os.environ.get("JINA_API_KEY")
        self._api_key = resolved_key.strip() if resolved_key and resolved_key.strip() else None
        self._has_key = bool(self._api_key)

        self._custom_client = http_client
        self._client: Optional[httpx.Client] = http_client

        self._query_cache: dict[str, list[float]] = {}

        logger.info(
            "Initialized JinaEmbeddingService (model=%s, dimension=%d, configured=%s, limits=%d RPM / %d TPM)",
            self.model,
            self.output_dimension,
            self.is_configured(),
            self.rate_config.requests_per_minute,
            self.rate_config.tokens_per_minute,
        )

    def __repr__(self) -> str:
        # Strictly never expose API key in string representation
        return (
            f"JinaEmbeddingService(model={self.model!r}, "
            f"dimension={self.output_dimension}, configured={self.is_configured()})"
        )

    def is_configured(self) -> bool:
        """Return True if an API client or key is configured and ready."""
        if self._custom_client is not None:
            return True
        if self._api_key:
            return True
        env_key = os.environ.get("JINA_API_KEY")
        return bool(env_key and env_key.strip())

    def get_model_name(self) -> str:
        return self.model

    def get_output_dimension(self) -> int:
        return self.output_dimension

    def _ensure_api_key(self) -> str:
        """Return configured API key or raise informative ValueError."""
        if self._api_key:
            return self._api_key
        env_key = os.environ.get("JINA_API_KEY")
        if env_key and env_key.strip():
            self._api_key = env_key.strip()
            self._has_key = True
            return self._api_key
        raise ValueError(
            "Jina API key is not configured. Please set the JINA_API_KEY "
            "environment variable or provide it in your .env file."
        )

    def _get_http_client(self) -> httpx.Client:
        """Return active httpx client or initialize default."""
        if self._custom_client is not None:
            return self._custom_client
        if self._client is None or self._client.is_closed:
            self._client = httpx.Client(timeout=transport_timeout(self.timeout),
                transport=BudgetTransport(response_limit=64_000_000), follow_redirects=False, trust_env=False,
                headers={'Accept-Encoding':'identity'})
        return self._client

    def count_tokens(self, texts: list[str]) -> int:
        """Conservative token count for Jina text batch budgeting."""
        if not texts:
            return 0
        return sum(estimate_token_count_safe(t) for t in texts)

    def _call_embed_with_retry(
        self, texts: list[str], task: str,
        wait_callback: Optional[Callable[[float, str], None]] = None,
    ) -> list[list[float]]:
        api_key = self._ensure_api_key()
        client = self._get_http_client()
        payload = {"model": self.model, "task": task, "dimensions": self.output_dimension,
                   "normalized": True, "input": texts}
        headers = {"Authorization": "Bearer " + api_key, "Content-Type": "application/json"}
        with operation_budget(self.operation_timeout) as budget:
            def send() -> list[list[float]]:
                self.rate_limiter.acquire(self.count_tokens(texts), wait_callback=wait_callback)
                budget.remaining()
                response = client.post(self.endpoint, json=payload, headers=headers,
                                       timeout=transport_timeout(self.timeout))
                if response.status_code != 200:
                    raise status_failure(response.status_code, response.headers)
                try:
                    data = response.json()
                    if not isinstance(data, dict) or "error" in data:
                        raise ValueError()
                    rows = data.get("data")
                    if not isinstance(rows, list) or len(rows) != len(texts):
                        raise ValueError()
                    indexed: dict[int, list[float]] = {}
                    for row in rows:
                        if not isinstance(row, dict) or type(row.get("index")) is not int:
                            raise ValueError()
                        index = row["index"]
                        if not 0 <= index < len(texts) or index in indexed:
                            raise ValueError()
                        indexed[index] = row.get("embedding")
                    vectors = [indexed[i] for i in range(len(texts))]
                    validate_vectors(vectors, len(texts), self.output_dimension)
                    # Query vectors cross the provider boundary too: reject
                    # float32 overflow/underflow-to-zero before retrieval can
                    # misclassify a malformed provider response as no evidence.
                    with np.errstate(over='ignore',invalid='ignore'):
                        checked = np.asarray(vectors,dtype=np.float32)
                    if not np.isfinite(checked).all() or not np.any(checked != 0,axis=1).all():
                        raise ValueError()
                    return vectors
                except (ValueError, TypeError, KeyError, OverflowError):
                    raise ProviderError('invalid_response') from None

            def retry(delay: float, code: str) -> None:
                logger.warning('Jina retry code=%s delay_seconds=%.2f', code, delay)
                if wait_callback is not None:
                    wait_callback(delay, code)

            return call_with_retry(send, budget, self.max_retries, self.backoff_factor, retry)

    def _batch_texts(self, texts: list[str]) -> list[list[str]]:
        """Partition texts into batches respecting max_batch_inputs and max_batch_tokens."""
        batches: list[list[str]] = []
        current_batch: list[str] = []
        current_tokens = 0

        for t in texts:
            if not isinstance(t, str) or not t.strip():
                raise ValueError("Embedding input must be nonempty text.")
            t_tokens = self.count_tokens([t])
            if t_tokens > self.rate_config.max_batch_tokens:
                raise ValueError("Embedding input exceeds the batch token limit; logical inputs cannot be split.")

            too_many_inputs = len(current_batch) >= self.rate_config.max_batch_inputs
            too_many_tokens = (current_tokens + t_tokens) > self.rate_config.max_batch_tokens

            if (too_many_inputs or too_many_tokens) and current_batch:
                batches.append(current_batch)
                current_batch = [t]
                current_tokens = t_tokens
            else:
                current_batch.append(t)
                current_tokens += t_tokens

        if current_batch:
            batches.append(current_batch)

        return batches

    def embed_documents(
        self,
        texts: list[str],
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
        wait_callback: Optional[Callable[[float, str], None]] = None,
    ) -> list[list[float]]:
        """Embed document chunks using task='retrieval.passage'."""
        if not texts:
            return []

        batches = self._batch_texts(texts)
        total_chunks = len(texts)
        logger.info(
            "Embedding %d document chunks across %d batch(es) using Jina model '%s'",
            total_chunks,
            len(batches),
            self.model,
        )

        all_embeddings: list[list[float]] = []
        completed = 0

        for batch_idx, batch in enumerate(batches):
            if progress_callback:
                progress_callback(
                    completed,
                    total_chunks,
                    f"Embedding batch {batch_idx + 1}/{len(batches)} ({len(batch)} chunks)...",
                )

            batch_embeddings = self._call_embed_with_retry(
                texts=batch,
                task="retrieval.passage",
                wait_callback=wait_callback,
            )
            all_embeddings.extend(batch_embeddings)
            completed = min(total_chunks, completed + len(batch))

            if progress_callback:
                progress_callback(
                    completed,
                    total_chunks,
                    f"Completed batch {batch_idx + 1}/{len(batches)}",
                )

        return all_embeddings

    def embed_queries(
        self,
        queries: list[str],
        wait_callback: Optional[Callable[[float, str], None]] = None,
    ) -> list[list[float]]:
        """Embed multiple queries using task='retrieval.query', batching requests."""
        if not queries:
            return []

        cleaned_queries = [(q or "").strip() for q in queries]
        for q in cleaned_queries:
            if not q:
                raise ValueError("Query string cannot be empty or whitespace.")

        results: list[Optional[list[float]]] = [self._query_cache.get(q) for q in cleaned_queries]
        uncached_indices: list[int] = [i for i, r in enumerate(results) if r is None]
        if not uncached_indices:
            return [r for r in results if r is not None]

        uncached_texts = [cleaned_queries[i] for i in uncached_indices]
        batches = self._batch_texts(uncached_texts)

        generated_embeddings: list[list[float]] = []
        for batch in batches:
            batch_emb = self._call_embed_with_retry(
                texts=batch,
                task="retrieval.query",
                wait_callback=wait_callback,
            )
            generated_embeddings.extend(batch_emb)

        if len(generated_embeddings) != len(uncached_texts):
            raise RuntimeError(
                f"Jina AI returned {len(generated_embeddings)} embeddings for {len(uncached_texts)} queries."
            )

        for idx, emb in zip(uncached_indices, generated_embeddings):
            if len(self._query_cache) >= 256:
                self._query_cache.pop(next(iter(self._query_cache)))
            self._query_cache[cleaned_queries[idx]] = emb
            results[idx] = emb

        return [r for r in results if r is not None]

    def embed_query(
        self,
        query: str,
        wait_callback: Optional[Callable[[float, str], None]] = None,
    ) -> list[float]:
        """Embed a single query using task='retrieval.query'."""
        query_text = (query or "").strip()
        if not query_text:
            raise ValueError("Query string cannot be empty or whitespace.")

        embeddings = self.embed_queries([query_text], wait_callback=wait_callback)
        if not embeddings or len(embeddings) == 0:
            raise RuntimeError("Jina AI returned empty embedding for query.")

        return embeddings[0]
