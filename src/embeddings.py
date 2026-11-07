"""Embedding service integration for ResearchLens.

Provides high-dimensional semantic embeddings using Jina AI (default: jina-embeddings-v5-text-small)
and Voyage AI (legacy/fallback: voyage-4-large), respecting API batch limits, handling rate limits,
pacing requests over rolling windows, and securing credentials.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
from src.validation import validate_vectors
import math
import os
import random
import threading
import time
from abc import ABC, abstractmethod
from typing import Any, Callable, Optional

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

import httpx

try:
    import voyageai
    from voyageai.error import (
        APIConnectionError,
        APIError,
        AuthenticationError,
        InvalidRequestError,
        RateLimitError,
        ServerError,
        ServiceUnavailableError,
        Timeout,
        VoyageError,
    )
except ImportError:
    voyageai = None
    APIConnectionError = Exception
    APIError = Exception
    AuthenticationError = Exception
    InvalidRequestError = Exception
    RateLimitError = Exception
    ServerError = Exception
    ServiceUnavailableError = Exception
    Timeout = Exception
    VoyageError = Exception

logger = logging.getLogger(__name__)


def estimate_token_count_safe(text: str) -> int:
    """Conservatively estimate token count for batching to ensure we stay under API limits.

    Using ~4 characters per token heuristic provides a safe estimate for text without over-counting.
    """
    if not text:
        return 0
    return max(1, len(text) // 4 + 1)


def split_oversized_text(text: str, max_chars: int) -> list[str]:
    """Cleanly split an oversized text chunk into sub-pieces without losing content."""
    if len(text) <= max_chars:
        return [text]

    for sep in ["\n\n", "\n", ". ", " "]:
        if sep in text:
            parts = text.split(sep)
            recombined: list[str] = []
            buf: list[str] = []
            buf_len = 0
            for p in parts:
                p_len = len(p) + (len(sep) if buf else 0)
                if buf_len + p_len > max_chars and buf:
                    recombined.append(sep.join(buf))
                    buf = [p]
                    buf_len = len(p)
                else:
                    buf.append(p)
                    buf_len += p_len
            if buf:
                recombined.append(sep.join(buf))
            if all(len(p) <= max_chars for p in recombined):
                return recombined

    # Fallback to character chunks if no delimiters found
    return [text[i : i + max_chars] for i in range(0, len(text), max_chars)]


@dataclass
class RateLimitConfig:
    """Configurable rate limiting and batch token budgeting.

    Defaults align with the Voyage AI free tier restrictions (3 RPM and 10K TPM).
    """

    requests_per_minute: int = 3
    tokens_per_minute: int = 10000
    max_batch_tokens: int = 8000
    max_batch_inputs: int = 1000
    safety_margin_tokens: int = 500  # Effective TPM = 9500
    retry_after_fallback: float = 21.0
    max_retries: int = 3
    backoff_factor: float = 1.5
    backoff_jitter: bool = True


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
                    self._blocked_until = 0.0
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
                time.sleep(wait_time)
                total_slept += wait_time

                # If time.sleep was mocked or returned early without sleeping wait_time
                post_now = time.time()
                if (post_now - now) < (wait_time * 0.5):
                    with self._lock:
                        self._history = [(ts - wait_time, tok) for ts, tok in self._history]

    def reset(self) -> None:
        """Clear limiter history and unblock immediately (for testing)."""
        with self._lock:
            self._history.clear()
            self._blocked_until = 0.0


# Module-level centralized rolling-window rate limiter ensuring all service instances
# across the application and Streamlit reruns share the exact same 3 RPM / 10K TPM window.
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


class VoyageEmbeddingService(EmbeddingService):
    """Official Voyage AI client implementation using voyage-4-large.

    Enforces input_type ('document' vs 'query'), default 1024-dim output,
    token-aware batch budgeting, centralized rolling-window rate-limiting (3 RPM / 10K TPM),
    Retry-After compliance, and strict API key security.
    """

    DEFAULT_MODEL = "voyage-4-large"
    DEFAULT_DIMENSION = 1024

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = DEFAULT_MODEL,
        output_dimension: int = DEFAULT_DIMENSION,
        max_retries: int = 3,
        backoff_factor: float = 1.5,
        timeout: float = 60.0,
        client: Optional[Any] = None,
        rate_limit_config: Optional[RateLimitConfig] = None,
        rate_limiter: Optional[RollingWindowRateLimiter] = None,
    ) -> None:
        """Initialize the Voyage AI embedding service.

        Args:
            api_key: Optional API key. If omitted, read from VOYAGE_API_KEY environment variable.
            model: Embedding model name (defaults to 'voyage-4-large').
            output_dimension: Target vector dimension (defaults to 1024).
            max_retries: Maximum attempts for transient network or rate-limit errors.
            backoff_factor: Multiplier for exponential backoff wait times.
            timeout: Request timeout in seconds.
            client: Optional pre-configured voyageai.Client (useful for dependency injection in tests).
            rate_limit_config: Rate limit and batch token budget configuration.
            rate_limiter: Shared RollingWindowRateLimiter instance. If None, uses the centralized
                         module-level rate limiter to ensure global 3 RPM enforcement.
        """
        self.model = model
        self.output_dimension = output_dimension
        self.max_retries = max_retries
        self.backoff_factor = backoff_factor
        self.timeout = timeout
        self.rate_config = rate_limit_config or RateLimitConfig(
            max_retries=max_retries,
            backoff_factor=backoff_factor,
        )
        # Centralized rate limiter ensures all service instances share the rolling 60s limit
        self.rate_limiter = rate_limiter or get_global_rate_limiter(self.rate_config)

        resolved_key = api_key or os.environ.get("VOYAGE_API_KEY")
        self._has_key = bool(resolved_key and resolved_key.strip())

        if client is not None:
            self._client = client
        elif self._has_key:
            self._client = voyageai.Client(
                api_key=resolved_key.strip() if resolved_key else None,
                timeout=timeout,
            )
        else:
            self._client = None

        logger.info(
            "Initialized VoyageEmbeddingService (model=%s, dimension=%d, configured=%s, limits=%d RPM / %d TPM)",
            self.model,
            self.output_dimension,
            self._has_key or client is not None,
            self.rate_config.requests_per_minute,
            self.rate_config.tokens_per_minute,
        )

    def __repr__(self) -> str:
        # Strictly never expose API key in string representation
        return (
            f"VoyageEmbeddingService(model={self.model!r}, "
            f"dimension={self.output_dimension}, configured={self.is_configured()})"
        )

    def is_configured(self) -> bool:
        """Return True if an API client or key is configured and ready."""
        return self._client is not None

    def get_model_name(self) -> str:
        return self.model

    def get_output_dimension(self) -> int:
        return self.output_dimension

    def _ensure_client(self) -> Any:
        """Check client readiness and return active client or raise informative error."""
        if self._client is None:
            # Re-check environment in case it was updated dynamically
            env_key = os.environ.get("VOYAGE_API_KEY")
            if env_key and env_key.strip():
                self._client = voyageai.Client(
                    api_key=env_key.strip(),
                    timeout=self.timeout,
                )
                self._has_key = True
                return self._client

            raise ValueError(
                "Voyage API key is not configured. Please set the VOYAGE_API_KEY "
                "environment variable or provide it in your .env file."
            )
        return self._client

    def count_tokens(self, texts: list[str]) -> int:
        """Accurately count tokens using the SDK client tokenizer if supported, or safe fallback."""
        if not texts:
            return 0
        if self._client is not None and hasattr(self._client, "count_tokens"):
            try:
                count = self._client.count_tokens(texts, model=self.model)
                if isinstance(count, int):
                    return count
            except Exception as exc:
                logger.debug("SDK count_tokens call failed (%s); using fallback estimator", exc)

        return sum(estimate_token_count_safe(t) for t in texts)

    def _call_embed_with_retry(
        self,
        texts: list[str],
        input_type: str,
        wait_callback: Optional[Callable[[float, str], None]] = None,
    ) -> list[list[float]]:
        """Call client.embed respecting rate limits, Retry-After headers, and exponential backoff."""
        client = self._ensure_client()
        attempt = 0
        last_error: Optional[Exception] = None

        # 1. Accurately count or estimate tokens for this request
        tokens_for_call = self.count_tokens(texts)

        while attempt <= self.max_retries:
            # Pace request through rolling-window rate limiter
            self.rate_limiter.acquire(tokens_for_call, wait_callback=wait_callback)

            try:
                result = client.embed(
                    texts=texts,
                    model=self.model,
                    input_type=input_type,
                    output_dimension=self.output_dimension,
                    output_dtype="float",
                    truncation=False,
                )
                return result.embeddings

            except AuthenticationError:
                logger.error("Voyage AI Authentication Error: invalid API key.")
                raise PermissionError(
                    "Voyage AI authentication failed: Invalid or expired API key. "
                    "Please check your VOYAGE_API_KEY configuration."
                ) from None

            except RateLimitError as exc:
                last_error = exc
                headers = getattr(exc, "headers", {}) or {}
                retry_after_header = (
                    headers.get("retry-after")
                    or headers.get("Retry-After")
                    or headers.get("RETRY-AFTER")
                )

                retry_after_sec: Optional[float] = None
                if retry_after_header:
                    try:
                        retry_after_sec = float(retry_after_header)
                    except (ValueError, TypeError):
                        pass

                if retry_after_sec is not None:
                    wait_sec = retry_after_sec
                elif self.backoff_factor < 1.0:
                    wait_sec = self.backoff_factor * (2**attempt)
                else:
                    wait_sec = self.rate_config.retry_after_fallback

                if self.rate_config.backoff_jitter and self.backoff_factor >= 1.0:
                    wait_sec += random.uniform(0.1, 1.0)

                msg = (
                    f"Voyage AI Rate limit exceeded (attempt {attempt + 1}/{self.max_retries + 1}). "
                    f"Waiting {wait_sec:.1f}s before retrying..."
                )
                logger.warning(msg)
                if wait_callback:
                    wait_callback(wait_sec, msg)
                time.sleep(wait_sec)
                attempt += 1

            except (Timeout, APIConnectionError, ServiceUnavailableError, ServerError) as exc:
                last_error = exc
                wait_sec = self.backoff_factor * (2**attempt)
                if self.rate_config.backoff_jitter:
                    wait_sec += random.uniform(0.1, 0.5)

                msg = (
                    f"Voyage AI transient error {type(exc).__name__} (attempt {attempt + 1}/{self.max_retries + 1}). "
                    f"Retrying in {wait_sec:.1f}s..."
                )
                logger.warning(msg)
                if wait_callback:
                    wait_callback(wait_sec, msg)
                time.sleep(wait_sec)
                attempt += 1

            except (InvalidRequestError, APIError, VoyageError) as exc:
                err_msg = str(exc)
                # Check for explicit billing/payment requirement
                http_status = getattr(exc, "http_status", None)
                if http_status == 402 or "payment method" in err_msg.lower() and "add a payment method" in err_msg.lower() and "reduced rate limits" not in err_msg.lower():
                    logger.error("Voyage AI Billing Error: %s", err_msg)
                    raise PermissionError(f"Voyage AI Billing Error: {err_msg}") from None

                logger.error("Voyage AI Request Error: %s", err_msg)
                raise RuntimeError(f"Voyage AI API request failed: {err_msg}") from None

            except Exception as exc:
                logger.error("Unexpected error during Voyage AI embedding: %s", exc)
                raise RuntimeError(f"Unexpected error while generating embeddings: {exc}") from None

        raise TimeoutError(
            f"Failed to generate embeddings after {self.max_retries + 1} attempts. "
            f"Last error: {last_error}"
        )

    def _batch_texts(self, texts: list[str]) -> list[list[str]]:
        """Partition texts into batches respecting max_batch_inputs and max_batch_tokens."""
        batches: list[list[str]] = []
        current_batch: list[str] = []
        current_tokens = 0

        # Max characters per chunk before splitting (~3 chars per token heuristic)
        max_chars = self.rate_config.max_batch_tokens * 3

        flattened_texts: list[str] = []
        for t in texts:
            t_tokens = self.count_tokens([t])
            if t_tokens > self.rate_config.max_batch_tokens:
                # Split oversized text cleanly without silent truncation
                sub_parts = split_oversized_text(t, max_chars)
                flattened_texts.extend(sub_parts)
            else:
                flattened_texts.append(t)

        for t in flattened_texts:
            t_tokens = self.count_tokens([t])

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
        """Embed document chunks using input_type='document' and batch partitioning.

        Args:
            texts: List of document text passages.
            progress_callback: Optional callback(completed_chunks, total_chunks, status_text).
            wait_callback: Optional callback(wait_seconds, reason_text) for rate limiter pacing.
        """
        if not texts:
            return []

        batches = self._batch_texts(texts)
        total_chunks = len(texts)
        logger.info(
            "Embedding %d document chunks across %d batch(es) using model '%s'",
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
                input_type="document",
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
        """Embed multiple queries using input_type='query', batching requests to conserve API quota.

        Checks internal query cache first. For any uncached queries, batches them into the minimum
        number of requests (subject to max_batch_tokens/max_batch_inputs) and records them into cache.
        """
        if not queries:
            return []

        cleaned_queries = [(q or "").strip() for q in queries]
        for q in cleaned_queries:
            if not q:
                raise ValueError("Query string cannot be empty or whitespace.")

        # Cache lookup
        if not hasattr(self, "_query_cache"):
            self._query_cache: dict[str, list[float]] = {}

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
                input_type="query",
                wait_callback=wait_callback,
            )
            generated_embeddings.extend(batch_emb)

        if len(generated_embeddings) != len(uncached_texts):
            raise RuntimeError(
                f"Voyage AI returned {len(generated_embeddings)} embeddings for {len(uncached_texts)} queries."
            )

        for idx, emb in zip(uncached_indices, generated_embeddings):
            self._query_cache[cleaned_queries[idx]] = emb
            results[idx] = emb

        return [r for r in results if r is not None]

    def embed_query(
        self,
        query: str,
        wait_callback: Optional[Callable[[float, str], None]] = None,
    ) -> list[float]:
        """Embed a single query using input_type='query' and shared rate limiter."""
        query_text = (query or "").strip()
        if not query_text:
            raise ValueError("Query string cannot be empty or whitespace.")

        embeddings = self.embed_queries([query_text], wait_callback=wait_callback)
        if not embeddings or len(embeddings) == 0:
            raise RuntimeError("Voyage AI returned empty embedding for query.")

        return embeddings[0]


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
        timeout: float = 60.0,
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
            self._client = httpx.Client(timeout=self.timeout)
        return self._client

    def count_tokens(self, texts: list[str]) -> int:
        """Conservative token count for Jina text batch budgeting."""
        if not texts:
            return 0
        return sum(estimate_token_count_safe(t) for t in texts)

    def _call_embed_with_retry(
        self,
        texts: list[str],
        task: str,
        wait_callback: Optional[Callable[[float, str], None]] = None,
    ) -> list[list[float]]:
        """Call Jina /v1/embeddings respecting rate limits, Retry-After headers, and exponential backoff."""
        api_key = self._ensure_api_key()
        client = self._get_http_client()
        attempt = 0
        last_error: Optional[Exception] = None

        tokens_for_call = self.count_tokens(texts)

        payload = {
            "model": self.model,
            "task": task,
            "dimensions": self.output_dimension,
            "normalized": True,
            "input": texts,
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        while attempt <= self.max_retries:
            self.rate_limiter.acquire(tokens_for_call, wait_callback=wait_callback)

            try:
                logger.info(
                    "Sending Jina AI embeddings request: model=%s, task=%s, inputs=%d, estimated_tokens=%d",
                    self.model,
                    task,
                    len(texts),
                    tokens_for_call,
                )
                response = client.post(self.endpoint, json=payload, headers=headers)

                if response.status_code == 200:
                    data = response.json()
                    if not isinstance(data, dict) or "error" in data:
                        raise ValueError("Malformed Jina embedding response.")
                    rows = data.get("data")
                    if not isinstance(rows, list) or len(rows) != len(texts):
                        raise ValueError("Jina embedding response count does not match inputs.")
                    indexed = {}
                    for row in rows:
                        if not isinstance(row, dict) or type(row.get("index")) is not int:
                            raise ValueError("Jina response has a missing or invalid index.")
                        index = row["index"]
                        if not 0 <= index < len(texts) or index in indexed:
                            raise ValueError("Jina response has duplicate or out-of-range indices.")
                        indexed[index] = row.get("embedding")
                    # Mapping by validated provider indices is part of the provider contract.
                    embeddings = [indexed[i] for i in range(len(texts))]
                    validate_vectors(embeddings, len(texts), self.output_dimension)
                    logger.info(
                        "Received Jina AI embeddings response: %d vectors returned (dim=%d, status=200)",
                        len(embeddings),
                        len(embeddings[0]) if embeddings else 0,
                    )
                    return embeddings

                elif response.status_code == 401:
                    logger.error("Jina AI Authentication Error: invalid API key.")
                    raise PermissionError(
                        "Jina AI authentication failed: Invalid or expired API key. "
                        "Please check your JINA_API_KEY configuration."
                    )

                elif response.status_code == 429:
                    last_error = RuntimeError(f"HTTP 429: {response.text}")
                    retry_after_header = response.headers.get("retry-after") or response.headers.get("Retry-After")
                    retry_after_sec: Optional[float] = None
                    if retry_after_header:
                        try:
                            retry_after_sec = float(retry_after_header)
                        except (ValueError, TypeError):
                            pass

                    wait_sec = (
                        retry_after_sec
                        if retry_after_sec is not None
                        else self.rate_config.retry_after_fallback
                    )
                    if self.rate_config.backoff_jitter:
                        wait_sec += random.uniform(0.1, 1.0)

                    msg = (
                        f"Jina AI Rate limit exceeded (attempt {attempt + 1}/{self.max_retries + 1}). "
                        f"Waiting {wait_sec:.1f}s before retrying..."
                    )
                    logger.warning(msg)
                    if wait_callback:
                        wait_callback(wait_sec, msg)
                    time.sleep(wait_sec)
                    attempt += 1

                elif response.status_code in (408, 500, 502, 503, 504):
                    last_error = RuntimeError(f"HTTP {response.status_code}: {response.text}")
                    wait_sec = self.backoff_factor * (2**attempt)
                    if self.rate_config.backoff_jitter:
                        wait_sec += random.uniform(0.1, 0.5)

                    msg = (
                        f"Jina AI server error HTTP {response.status_code} (attempt {attempt + 1}/{self.max_retries + 1}). "
                        f"Retrying in {wait_sec:.1f}s..."
                    )
                    logger.warning(msg)
                    if wait_callback:
                        wait_callback(wait_sec, msg)
                    time.sleep(wait_sec)
                    attempt += 1

                else:
                    err_text = response.text
                    logger.error("Jina AI Request Error (%d): %s", response.status_code, err_text)
                    raise RuntimeError(f"Jina AI API request failed with status {response.status_code}: {err_text}")

            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_error = exc
                wait_sec = self.backoff_factor * (2**attempt)
                if self.rate_config.backoff_jitter:
                    wait_sec += random.uniform(0.1, 0.5)

                msg = (
                    f"Jina AI network error {type(exc).__name__} (attempt {attempt + 1}/{self.max_retries + 1}). "
                    f"Retrying in {wait_sec:.1f}s..."
                )
                logger.warning(msg)
                if wait_callback:
                    wait_callback(wait_sec, msg)
                time.sleep(wait_sec)
                attempt += 1

            except PermissionError:
                raise

            except Exception as exc:
                logger.error("Unexpected error during Jina AI embedding: %s", exc)
                raise RuntimeError(f"Unexpected error while generating Jina embeddings: {exc}") from exc

        raise TimeoutError(
            f"Failed to generate Jina embeddings after {self.max_retries + 1} attempts. "
            f"Last error: {last_error}"
        )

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
