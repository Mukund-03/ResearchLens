"""Offline tests for Jina embeddings and shared rate-limit/caching behavior."""

from __future__ import annotations

import os
import unittest
from unittest.mock import MagicMock, patch

from src.embeddings import (
    JinaEmbeddingService, get_global_rate_limiter,
)


class TestEmbeddingRateLimits(unittest.TestCase):
    """Provider-independent pacing behavior retained by the Jina client."""

    def test_rate_limit_config_custom_values(self) -> None:
        """RateLimitConfig must accept custom overrides for enterprise or customized accounts."""
        from src.embeddings import RateLimitConfig
        cfg = RateLimitConfig(
            requests_per_minute=300,
            tokens_per_minute=1000000,
            max_batch_tokens=32000,
            safety_margin_tokens=5000,
        )
        self.assertEqual(cfg.requests_per_minute, 300)
        self.assertEqual(cfg.tokens_per_minute, 1000000)
        self.assertEqual(cfg.max_batch_tokens, 32000)
        self.assertEqual(cfg.safety_margin_tokens, 5000)


    def test_rate_limiter_rpm_and_tpm_pacing(self) -> None:
        """RollingWindowRateLimiter must pace requests when RPM or TPM limits are reached."""
        from src.embeddings import RateLimitConfig, RollingWindowRateLimiter

        cfg = RateLimitConfig(
            requests_per_minute=2,
            tokens_per_minute=100,
            safety_margin_tokens=10,  # Effective TPM = 90
        )
        limiter = RollingWindowRateLimiter(config=cfg)

        # 1. First request with 40 tokens -> succeeds immediately
        slept1 = limiter.acquire(tokens=40)
        self.assertEqual(slept1, 0.0)

        # 2. Second request with 40 tokens -> succeeds immediately (count=2 <= 2 RPM, total=80 <= 90 TPM)
        slept2 = limiter.acquire(tokens=40)
        self.assertEqual(slept2, 0.0)

        # 3. Third request within window would breach 2 RPM -> acquire must calculate wait and simulate sleep
        wait_calls: list[tuple[float, str]] = []
        with patch("src.embeddings.time.sleep", return_value=None):
            slept3 = limiter.acquire(tokens=10, wait_callback=lambda s, r: wait_calls.append((s, r)))
            self.assertGreater(slept3, 0.0)
            self.assertEqual(len(wait_calls), 1)
            self.assertIn("RPM limit", wait_calls[0][1])


class TestJinaEmbeddingService(unittest.TestCase):
    """Test suite verifying Jina AI embeddings, task configuration, batching, and error handling."""

    def setUp(self) -> None:
        from src.embeddings import reset_global_rate_limiter
        reset_global_rate_limiter()
        self.mock_http = MagicMock()
        self.fake_key = "jina_test_key_12345"

    def test_missing_api_key_raises(self) -> None:
        """When JINA_API_KEY is not set and no key passed, embedding raises ValueError."""
        from src.embeddings import JinaEmbeddingService
        with patch.dict(os.environ, {}, clear=True):
            service = JinaEmbeddingService(api_key=None, http_client=None)
            with self.assertRaises(ValueError) as ctx:
                service.embed_documents(["Test passage."])
            self.assertIn("Jina API key is not configured", str(ctx.exception))

    def test_embed_documents_payload_and_parsing(self) -> None:
        """Verify model='jina-embeddings-v5-text-small', task='retrieval.passage', 1024-dim, normalized."""
        from src.embeddings import JinaEmbeddingService

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "model": "jina-embeddings-v5-text-small",
            "data": [
                {"index": 0, "embedding": [0.1] * 1024},
                {"index": 1, "embedding": [0.4] * 1024},
            ],
            "usage": {"total_tokens": 40},
        }
        self.mock_http.post.return_value = mock_resp

        service = JinaEmbeddingService(
            api_key=self.fake_key,
            http_client=self.mock_http,
            output_dimension=1024,
        )

        texts = ["Document passage 1", "Document passage 2"]
        vectors = service.embed_documents(texts)

        self.assertEqual(len(vectors), 2)
        self.assertEqual(vectors[0], [0.1] * 1024)
        self.assertEqual(vectors[1], [0.4] * 1024)

        self.mock_http.post.assert_called_once()
        call_args, call_kwargs = self.mock_http.post.call_args
        self.assertEqual(call_args[0], "https://api.jina.ai/v1/embeddings")
        payload = call_kwargs["json"]
        self.assertEqual(payload["model"], "jina-embeddings-v5-text-small")
        self.assertEqual(payload["task"], "retrieval.passage")
        self.assertEqual(payload["dimensions"], 1024)
        self.assertTrue(payload["normalized"])
        self.assertEqual(payload["input"], texts)
        headers = call_kwargs["headers"]
        self.assertEqual(headers["Authorization"], f"Bearer {self.fake_key}")

    def test_embed_query_task_and_caching(self) -> None:
        """Verify task='retrieval.query' for queries and caching."""
        from src.embeddings import JinaEmbeddingService

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "model": "jina-embeddings-v5-text-small",
            "data": [
                {"index": 0, "embedding": [0.7] * 1024},
            ],
            "usage": {"total_tokens": 15},
        }
        self.mock_http.post.return_value = mock_resp

        service = JinaEmbeddingService(
            api_key=self.fake_key,
            http_client=self.mock_http,
            output_dimension=1024,
        )

        vec = service.embed_query("What is the throughput?")
        self.assertEqual(vec, [0.7] * 1024)

        payload = self.mock_http.post.call_args[1]["json"]
        self.assertEqual(payload["task"], "retrieval.query")
        self.assertEqual(payload["input"], ["What is the throughput?"])

        # Cached query should not trigger another HTTP post
        cached_vec = service.embed_query("What is the throughput?")
        self.assertEqual(cached_vec, [0.7] * 1024)
        self.assertEqual(self.mock_http.post.call_count, 1)

    def test_authentication_error_handling(self) -> None:
        """HTTP 401 raises PermissionError without leaking credentials."""
        from src.embeddings import JinaEmbeddingService

        mock_resp = MagicMock()
        mock_resp.status_code = 401
        mock_resp.text = "Invalid API key"
        self.mock_http.post.return_value = mock_resp

        service = JinaEmbeddingService(
            api_key=self.fake_key,
            http_client=self.mock_http,
        )

        with self.assertRaises(PermissionError) as ctx:
            service.embed_documents(["Test text."])
        self.assertIn("authentication_failed", str(ctx.exception))
        self.assertNotIn(self.fake_key, str(ctx.exception))

    def test_rate_limit_retry_handling(self) -> None:
        """HTTP 429 retries with Retry-After header and succeeds."""
        from src.embeddings import JinaEmbeddingService

        rate_limit_resp = MagicMock()
        rate_limit_resp.status_code = 429
        rate_limit_resp.headers = {"retry-after": "0.01"}
        rate_limit_resp.text = "Rate limit exceeded"

        success_resp = MagicMock()
        success_resp.status_code = 200
        success_resp.json.return_value = {
            "model": "jina-embeddings-v5-text-small",
            "data": [{"index": 0, "embedding": [0.1] * 1024}],
        }

        self.mock_http.post.side_effect = [rate_limit_resp, success_resp]

        service = JinaEmbeddingService(
            api_key=self.fake_key,
            http_client=self.mock_http,
            backoff_factor=0.01,
        )

        vectors = service.embed_documents(["Passage."])
        self.assertEqual(len(vectors), 1)
        self.assertEqual(vectors[0], [0.1] * 1024)
        self.assertEqual(self.mock_http.post.call_count, 2)

    def test_cache_key_isolation_for_incompatible_configuration(self) -> None:
        """Incompatible model metadata must never authorize current Jina vectors."""
        from src.storage import LocalVectorStore

        store = LocalVectorStore()
        service = JinaEmbeddingService(api_key=self.fake_key)
        current_key = store.compute_cache_key(
            doc_content_hash="abc123doc", chunk_config_hash="xyz789chunk",
            model_name=service.get_model_name(), dimension=service.get_output_dimension(),
        )
        incompatible_key = store.compute_cache_key(
            doc_content_hash="abc123doc", chunk_config_hash="xyz789chunk",
            model_name="incompatible-model-fixture", dimension=1024,
        )
        self.assertNotEqual(current_key, incompatible_key)

    def test_shared_global_rate_limiter_across_instances(self) -> None:
        """Jina clients share the same process-local quota window."""
        first = JinaEmbeddingService(api_key=self.fake_key, http_client=self.mock_http)
        second = JinaEmbeddingService(api_key=self.fake_key, http_client=self.mock_http)
        self.assertIs(first.rate_limiter, second.rate_limiter)
        self.assertIs(first.rate_limiter, get_global_rate_limiter())

    def test_api_key_security(self) -> None:
        """Jina credentials must stay out of the service representation."""
        service = JinaEmbeddingService(api_key=self.fake_key, http_client=self.mock_http)
        self.assertNotIn(self.fake_key, repr(service))
        self.assertIn("jina-embeddings-v5-text-small", repr(service))

    def test_upstream_failure_is_visible_for_documents_and_queries(self) -> None:
        """Failed embeddings raise a controlled error and keep the Jina endpoint."""
        from src.provider_policy import ProviderError

        self.mock_http.post.return_value.status_code = 503
        self.mock_http.post.return_value.headers = {}
        service = JinaEmbeddingService(
            api_key=self.fake_key, http_client=self.mock_http, max_retries=0,
        )
        for operation in (service.embed_documents, service.embed_queries):
            with self.subTest(operation=operation.__name__):
                with self.assertRaises(ProviderError) as raised:
                    operation(["Scientific evidence"])
                self.assertEqual(raised.exception.code, "upstream_unavailable")
                self.assertNotIn(self.fake_key, str(raised.exception))
                self.assertEqual(service._query_cache, {})
        self.assertEqual(self.mock_http.post.call_count, 2)
        self.assertTrue(all(call.args[0] == JinaEmbeddingService.DEFAULT_ENDPOINT
                            for call in self.mock_http.post.call_args_list))
        self.assertEqual(service.get_model_name(), "jina-embeddings-v5-text-small")
        self.assertEqual(service.get_output_dimension(), 1024)


if __name__ == "__main__":
    unittest.main()
