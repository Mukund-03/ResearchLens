"""Unit tests for VoyageEmbeddingService with mocked Voyage AI SDK."""

from __future__ import annotations

import os
import unittest
from unittest.mock import MagicMock, patch

import voyageai
from voyageai.error import AuthenticationError, RateLimitError
from src.embeddings import VoyageEmbeddingService


class TestVoyageEmbeddingService(unittest.TestCase):
    """Test suite verifying Voyage AI embeddings, batching, retries, and credential security."""

    def setUp(self) -> None:
        from src.embeddings import reset_global_rate_limiter
        reset_global_rate_limiter()
        self.mock_client = MagicMock()
        self.fake_key = "pa-secret-key-1234567890"

    def test_missing_api_key_raises(self) -> None:
        """When no API key is provided and environment variable is unset, embed must raise ValueError."""
        with patch.dict(os.environ, {}, clear=True):
            service = VoyageEmbeddingService(api_key=None, client=None)
            with self.assertRaises(ValueError) as ctx:
                service.embed_documents(["Test document text."])
            self.assertIn("Voyage API key is not configured", str(ctx.exception))

    def test_embed_documents_mocked(self) -> None:
        """Verify model='voyage-4-large', input_type='document', dimension=1024, float dtype."""
        mock_result = MagicMock()
        mock_result.embeddings = [[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]]
        self.mock_client.embed.return_value = mock_result

        service = VoyageEmbeddingService(
            api_key=self.fake_key,
            client=self.mock_client,
            output_dimension=1024,
        )

        texts = ["Passage one on encryption.", "Passage two on database security."]
        vectors = service.embed_documents(texts)

        self.assertEqual(len(vectors), 2)
        self.assertEqual(vectors[0], [0.1, 0.2, 0.3])
        self.mock_client.embed.assert_called_once_with(
            texts=texts,
            model="voyage-4-large",
            input_type="document",
            output_dimension=1024,
            output_dtype="float",
            truncation=False,
        )

    def test_embed_query_mocked(self) -> None:
        """Verify model='voyage-4-large', input_type='query', dimension=1024."""
        mock_result = MagicMock()
        mock_result.embeddings = [[0.7, 0.8, 0.9]]
        self.mock_client.embed.return_value = mock_result

        service = VoyageEmbeddingService(
            api_key=self.fake_key,
            client=self.mock_client,
            output_dimension=1024,
        )

        query = "What is the AES key size?"
        vec = service.embed_query(query)

        self.assertEqual(vec, [0.7, 0.8, 0.9])
        self.mock_client.embed.assert_called_once_with(
            texts=[query],
            model="voyage-4-large",
            input_type="query",
            output_dimension=1024,
            output_dtype="float",
            truncation=False,
        )

    def test_batch_limit_partitioning(self) -> None:
        """A list of 1,500 inputs must be partitioned across batches (<= 1,000 each)."""
        texts = [f"Text chunk number {i}" for i in range(1500)]

        # Mock responses for 2 batches: 1000 items and 500 items
        res1 = MagicMock()
        res1.embeddings = [[0.1] * 10] * 1000
        res2 = MagicMock()
        res2.embeddings = [[0.2] * 10] * 500

        self.mock_client.embed.side_effect = [res1, res2]

        service = VoyageEmbeddingService(
            api_key=self.fake_key,
            client=self.mock_client,
        )
        vectors = service.embed_documents(texts)

        self.assertEqual(len(vectors), 1500)
        self.assertEqual(self.mock_client.embed.call_count, 2)
        # Verify first batch had 1000 items, second batch had 500 items
        call_args_list = self.mock_client.embed.call_args_list
        self.assertEqual(len(call_args_list[0].kwargs["texts"]), 1000)
        self.assertEqual(len(call_args_list[1].kwargs["texts"]), 500)

    @patch("src.embeddings.time.sleep", return_value=None)
    def test_rate_limit_and_retry(self, mock_sleep: MagicMock) -> None:
        """RateLimitError must trigger backoff retry and succeed upon next attempt."""
        res_success = MagicMock()
        res_success.embeddings = [[0.5, 0.5]]

        self.mock_client.embed.side_effect = [
            RateLimitError("Rate limit exceeded"),
            res_success,
        ]

        service = VoyageEmbeddingService(
            api_key=self.fake_key,
            client=self.mock_client,
            backoff_factor=0.01,
        )
        vectors = service.embed_documents(["Retry text"])

        self.assertEqual(len(vectors), 1)
        self.assertEqual(self.mock_client.embed.call_count, 2)
        mock_sleep.assert_called_once()

    def test_authentication_error_handling(self) -> None:
        """AuthenticationError must raise PermissionError with clean message."""
        self.mock_client.embed.side_effect = AuthenticationError("Invalid API key")

        service = VoyageEmbeddingService(
            api_key=self.fake_key,
            client=self.mock_client,
        )
        with self.assertRaises(PermissionError) as ctx:
            service.embed_documents(["Test passage"])

        self.assertIn("Invalid or expired API key", str(ctx.exception))
        # Ensure secret key is NOT in error string
        self.assertNotIn(self.fake_key, str(ctx.exception))

    def test_empty_query_safe(self) -> None:
        """Empty or whitespace query must raise ValueError before network attempt."""
        service = VoyageEmbeddingService(api_key=self.fake_key, client=self.mock_client)
        with self.assertRaises(ValueError):
            service.embed_query("")
        with self.assertRaises(ValueError):
            service.embed_query("   ")
        self.mock_client.embed.assert_not_called()

    def test_empty_documents_safe(self) -> None:
        """Empty documents list must return [] immediately without network call."""
        service = VoyageEmbeddingService(api_key=self.fake_key, client=self.mock_client)
        result = service.embed_documents([])
        self.assertEqual(result, [])
        self.mock_client.embed.assert_not_called()

    def test_api_key_security(self) -> None:
        """API key must never be logged or exposed in __repr__."""
        service = VoyageEmbeddingService(api_key=self.fake_key, client=self.mock_client)
        repr_str = repr(service)
        self.assertNotIn(self.fake_key, repr_str)
        self.assertIn("voyage-4-large", repr_str)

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

    def test_rate_limit_retry_after_header_handling(self) -> None:
        """RateLimitError with Retry-After header must wait for the specified duration."""
        from voyageai.error import RateLimitError

        res_success = MagicMock()
        res_success.embeddings = [[0.1, 0.2]]

        err_with_header = RateLimitError("Rate limit exceeded")
        err_with_header.headers = {"Retry-After": "4.5"}

        self.mock_client.embed.side_effect = [err_with_header, res_success]

        sleeps: list[float] = []
        with patch("src.embeddings.time.sleep", side_effect=lambda s: sleeps.append(s)):
            service = VoyageEmbeddingService(
                api_key=self.fake_key,
                client=self.mock_client,
            )
            vectors = service.embed_documents(["Check retry after"])

        self.assertEqual(len(vectors), 1)
        self.assertEqual(self.mock_client.embed.call_count, 2)
        self.assertTrue(any(s >= 4.5 for s in sleeps))

    def test_billing_error_not_retried(self) -> None:
        """Billing / PaymentRequired errors must raise PermissionError immediately without retries."""
        from voyageai.error import APIError

        billing_err = APIError("Please add a payment method in your billing page to enable services.")
        billing_err.http_status = 402
        self.mock_client.embed.side_effect = billing_err

        service = VoyageEmbeddingService(
            api_key=self.fake_key,
            client=self.mock_client,
        )

        with self.assertRaises(PermissionError) as ctx:
            service.embed_documents(["Test payment required"])

        self.assertIn("Billing Error", str(ctx.exception))
        # Must fail immediately on attempt 1 without retries
        self.assertEqual(self.mock_client.embed.call_count, 1)

    def test_oversized_text_splitting_without_truncation(self) -> None:
        """An oversized text chunk exceeding max_batch_tokens must be split cleanly into valid batches."""
        from src.embeddings import RateLimitConfig

        # Create a single chunk that has ~500 words
        long_paragraph = " ".join([f"Word{i} scientific term evaluation." for i in range(500)])

        mock_res = MagicMock()
        mock_res.embeddings = [[0.1] * 10]
        self.mock_client.embed.return_value = mock_res

        # Set max_batch_tokens small (e.g. 50 tokens) to trigger splitting
        cfg = RateLimitConfig(max_batch_tokens=50, max_batch_inputs=10)
        service = VoyageEmbeddingService(
            api_key=self.fake_key,
            client=self.mock_client,
            rate_limit_config=cfg,
        )

        batches = service._batch_texts([long_paragraph])
        # Text must be split into multiple sub-batches
        self.assertGreater(len(batches), 1)
        # All original words must be accounted for across batches
        combined_text = " ".join([" ".join(b) for b in batches])
        self.assertIn("Word0", combined_text)
        self.assertIn("Word499", combined_text)

    def test_sdk_token_counter_used_when_available(self) -> None:
        """If client exposes count_tokens, service uses it accurately."""
        self.mock_client.count_tokens.return_value = 42

        service = VoyageEmbeddingService(
            api_key=self.fake_key,
            client=self.mock_client,
        )
        count = service.count_tokens(["Sample scientific sentence."])
        self.assertEqual(count, 42)
        self.mock_client.count_tokens.assert_called_once()

    def test_shared_global_rate_limiter_across_instances(self) -> None:
        """Multiple VoyageEmbeddingService instances must share the same global rate limiter by default."""
        from src.embeddings import get_global_rate_limiter, reset_global_rate_limiter
        reset_global_rate_limiter()

        service1 = VoyageEmbeddingService(api_key=self.fake_key, client=self.mock_client)
        service2 = VoyageEmbeddingService(api_key=self.fake_key, client=self.mock_client)

        self.assertIs(service1.rate_limiter, service2.rate_limiter)
        self.assertIs(service1.rate_limiter, get_global_rate_limiter())

    def test_embed_queries_batches_into_single_api_call(self) -> None:
        """embed_queries must send multiple questions in a single batched API call and cache results."""
        mock_result = MagicMock()
        mock_result.embeddings = [[0.1, 0.2], [0.3, 0.4], [0.5, 0.6]]
        self.mock_client.embed.return_value = mock_result

        service = VoyageEmbeddingService(
            api_key=self.fake_key,
            client=self.mock_client,
            output_dimension=2,
        )

        queries = [
            "What is the system methodology?",
            "What sensors are used?",
            "What were the experimental results?",
        ]
        vectors = service.embed_queries(queries)

        self.assertEqual(len(vectors), 3)
        self.assertEqual(vectors[0], [0.1, 0.2])
        self.assertEqual(vectors[1], [0.3, 0.4])
        self.assertEqual(vectors[2], [0.5, 0.6])

        # Exactly 1 API call made for all 3 queries
        self.assertEqual(self.mock_client.embed.call_count, 1)
        self.mock_client.embed.assert_called_once_with(
            texts=queries,
            model="voyage-4-large",
            input_type="query",
            output_dimension=2,
            output_dtype="float",
            truncation=False,
        )

        # Repeating any of the queries should hit cache and NOT issue another API call
        cached_vec = service.embed_query("What sensors are used?")
        self.assertEqual(cached_vec, [0.3, 0.4])
        self.assertEqual(self.mock_client.embed.call_count, 1)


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
                {"index": 0, "embedding": [0.1, 0.2, 0.3]},
                {"index": 1, "embedding": [0.4, 0.5, 0.6]},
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
        self.assertEqual(vectors[0], [0.1, 0.2, 0.3])
        self.assertEqual(vectors[1], [0.4, 0.5, 0.6])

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
                {"index": 0, "embedding": [0.7, 0.8, 0.9]},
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
        self.assertEqual(vec, [0.7, 0.8, 0.9])

        payload = self.mock_http.post.call_args[1]["json"]
        self.assertEqual(payload["task"], "retrieval.query")
        self.assertEqual(payload["input"], ["What is the throughput?"])

        # Cached query should not trigger another HTTP post
        cached_vec = service.embed_query("What is the throughput?")
        self.assertEqual(cached_vec, [0.7, 0.8, 0.9])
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
        self.assertIn("Jina AI authentication failed", str(ctx.exception))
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
            "data": [{"index": 0, "embedding": [0.1, 0.2]}],
        }

        self.mock_http.post.side_effect = [rate_limit_resp, success_resp]

        service = JinaEmbeddingService(
            api_key=self.fake_key,
            http_client=self.mock_http,
            backoff_factor=0.01,
        )

        vectors = service.embed_documents(["Passage."])
        self.assertEqual(len(vectors), 1)
        self.assertEqual(vectors[0], [0.1, 0.2])
        self.assertEqual(self.mock_http.post.call_count, 2)

    def test_jina_cache_key_isolation_from_voyage(self) -> None:
        """Confirm that Jina embeddings generate distinct cache keys from Voyage."""
        from src.embeddings import JinaEmbeddingService, VoyageEmbeddingService
        from src.storage import LocalVectorStore

        store = LocalVectorStore()
        doc_hash = "abc123doc"
        chunk_hash = "xyz789chunk"

        jina = JinaEmbeddingService(api_key="key")
        voyage = VoyageEmbeddingService(api_key="key", client=MagicMock())

        key_jina = store.compute_cache_key(
            doc_content_hash=doc_hash,
            chunk_config_hash=chunk_hash,
            model_name=jina.get_model_name(),
            dimension=jina.get_output_dimension(),
        )
        key_voyage = store.compute_cache_key(
            doc_content_hash=doc_hash,
            chunk_config_hash=chunk_hash,
            model_name=voyage.get_model_name(),
            dimension=voyage.get_output_dimension(),
        )

        self.assertNotEqual(key_jina, key_voyage)
        self.assertEqual(jina.get_model_name(), "jina-embeddings-v5-text-small")
        self.assertEqual(voyage.get_model_name(), "voyage-4-large")


if __name__ == "__main__":
    unittest.main()
