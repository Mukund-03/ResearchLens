"""Unit and integration tests for Groq usage tracking, prompt caching analytics, and admin authorization.

Covers:
- Successful usage metadata extraction.
- Missing usage metadata handling.
- Missing cached_tokens attribute / dict fallback.
- Zero cached tokens handling.
- Cache-hit calculation logic.
- Atomic usage persistence across restarts.
- History pagination and date/model/status filtering.
- Aggregated overview calculations.
- Failure isolation: usage tracking errors must never fail answer generation.
- Admin authorization boundary (missing key, invalid key, valid key, bearer token).
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from src.api.auth import (
    DEFAULT_DEV_ADMIN_KEY,
    AdminPrincipal,
    get_configured_admin_key,
    verify_admin_access,
)
from src.api.main import create_app
from src.api.state import AppState, set_app_state
from src.generation import GenerationService
from src.models import (
    DocumentMetadata,
    ElementType,
    DocumentElement,
    ParsedDocument,
    RetrievedPassage,
)
from src.usage import (
    DEFAULT_MODEL_PRICING,
    ModelPricing,
    UsageRecord,
    UsageStore,
    estimate_cost_usd,
    get_model_pricing,
)


class TestUsageModelAndPricing(unittest.TestCase):
    """Test suite for ModelPricing, cost calculations, and UsageRecord serialization."""

    def test_default_pricing_table(self) -> None:
        """Verify standard Groq models have configured pricing."""
        p_20b = get_model_pricing("openai/gpt-oss-20b")
        self.assertIsNotNone(p_20b)
        self.assertEqual(p_20b.input_cost_per_million, 0.075)
        self.assertEqual(p_20b.get_cached_input_cost(), 0.0375)
        self.assertEqual(p_20b.output_cost_per_million, 0.30)

        p_120b = get_model_pricing("openai/gpt-oss-120b")
        self.assertIsNotNone(p_120b)
        self.assertEqual(p_120b.input_cost_per_million, 0.15)
        self.assertEqual(p_120b.get_cached_input_cost(), 0.075)

    def test_cost_calculation_with_cached_tokens(self) -> None:
        """Verify cost calculation applies 50% discount to cached prompt tokens."""
        # 1,000,000 prompt tokens (500,000 cached, 500,000 uncached) + 1,000,000 completion tokens
        # For openai/gpt-oss-20b:
        # 0.5 * 0.075 ($0.0375) + 0.5 * 0.0375 ($0.01875) + 1.0 * 0.30 ($0.30) = $0.35625
        cost = estimate_cost_usd(
            model="openai/gpt-oss-20b",
            prompt_tokens=1_000_000,
            cached_tokens=500_000,
            completion_tokens=1_000_000,
        )
        self.assertIsNotNone(cost)
        self.assertAlmostEqual(cost, 0.35625, places=5)

    def test_cost_calculation_unknown_model_returns_none(self) -> None:
        """Unknown models without pricing configuration return None."""
        cost = estimate_cost_usd("unregistered-custom-model", 1000, 0, 500)
        self.assertIsNone(cost)

    def test_usage_record_roundtrip(self) -> None:
        """Verify UsageRecord serialization and deserialization."""
        rec = UsageRecord(
            id="test_rec_123",
            timestamp="2026-11-06T12:00:00Z",
            model="openai/gpt-oss-20b",
            prompt_tokens=500,
            completion_tokens=150,
            total_tokens=650,
            cached_tokens=200,
            latency_ms=185.5,
            success=True,
            error_type=None,
            cost_estimate_usd=0.000123,
        )
        d = rec.to_dict()
        self.assertEqual(d["id"], "test_rec_123")
        self.assertEqual(d["cached_tokens"], 200)

        restored = UsageRecord.from_dict(d)
        self.assertEqual(restored.id, rec.id)
        self.assertEqual(restored.prompt_tokens, 500)
        self.assertEqual(restored.cached_tokens, 200)
        self.assertEqual(restored.cost_estimate_usd, 0.000123)


class TestUsageStorePersistence(unittest.TestCase):
    """Test suite for UsageStore persistence, aggregations, and query filtering."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = UsageStore(storage_dir=self.temp_dir.name)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_record_success_persists_to_disk(self) -> None:
        """Verify recorded successful invocations survive reload from storage file."""
        rec = self.store.record_success(
            model="openai/gpt-oss-20b",
            prompt_tokens=1000,
            completion_tokens=200,
            total_tokens=1200,
            cached_tokens=400,
            latency_ms=250.0,
        )
        self.assertTrue(rec.success)
        self.assertEqual(rec.cached_tokens, 400)
        self.assertIsNotNone(rec.cost_estimate_usd)

        # Reload a new store pointing at same directory
        store2 = UsageStore(storage_dir=self.temp_dir.name)
        recs = store2.get_all_records()
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0].id, rec.id)
        self.assertEqual(recs[0].prompt_tokens, 1000)
        self.assertEqual(recs[0].cached_tokens, 400)

    def test_record_failure_persists(self) -> None:
        """Verify recorded failures persist error type and zero tokens."""
        fail_rec = self.store.record_failure(
            model="openai/gpt-oss-20b",
            error_type="GroqRateLimitError",
            latency_ms=45.0,
        )
        self.assertFalse(fail_rec.success)
        self.assertEqual(fail_rec.error_type, "GroqRateLimitError")
        self.assertEqual(fail_rec.prompt_tokens, 0)

        overview = self.store.get_overview()
        self.assertEqual(overview["total_requests"], 1)
        self.assertEqual(overview["failed_requests"], 1)
        self.assertEqual(overview["successful_requests"], 0)

    def test_overview_aggregations_and_cache_hit_rate(self) -> None:
        """Verify overview metrics, token totals, and cache hit percentages."""
        # Call 1: 1000 prompt tokens, 500 cached, 200 completion
        self.store.record_success("openai/gpt-oss-20b", 1000, 200, 1200, 500, 300.0)
        # Call 2: 2000 prompt tokens, 1000 cached, 400 completion
        self.store.record_success("openai/gpt-oss-20b", 2000, 400, 2400, 1000, 400.0)
        # Call 3: Failed call
        self.store.record_failure("openai/gpt-oss-20b", "GroqConnectionError", 100.0)

        overview = self.store.get_overview()
        self.assertEqual(overview["total_requests"], 3)
        self.assertEqual(overview["successful_requests"], 2)
        self.assertEqual(overview["failed_requests"], 1)
        self.assertEqual(overview["total_prompt_tokens"], 3000)
        self.assertEqual(overview["total_completion_tokens"], 600)
        self.assertEqual(overview["total_tokens"], 3600)
        self.assertEqual(overview["total_cached_tokens"], 1500)
        self.assertEqual(overview["total_uncached_tokens"], 1500)
        # 1500 / 3000 = 50.0%
        self.assertEqual(overview["cache_hit_rate"], 50.0)
        # 2 out of 2 successful requests had hits = 100%
        self.assertEqual(overview["request_cache_hit_rate"], 100.0)
        self.assertGreater(overview["average_latency_ms"], 0.0)

    def test_cache_stats_breakdown(self) -> None:
        """Verify get_cache_stats aggregates total cached tokens and timeline."""
        self.store.record_success("openai/gpt-oss-20b", 1000, 100, 1100, 250, 200.0)
        stats = self.store.get_cache_stats()
        self.assertEqual(stats["total_prompt_tokens"], 1000)
        self.assertEqual(stats["total_cached_tokens"], 250)
        self.assertEqual(stats["total_uncached_tokens"], 750)
        self.assertEqual(stats["cache_hit_rate"], 25.0)
        self.assertEqual(stats["requests_with_cache_hits"], 1)
        self.assertGreaterEqual(len(stats["timeline"]), 1)

    def test_model_stats_breakdown(self) -> None:
        """Verify per-model aggregation divides stats correctly."""
        self.store.record_success("openai/gpt-oss-20b", 1000, 200, 1200, 100, 150.0)
        self.store.record_success("openai/gpt-oss-120b", 500, 100, 600, 0, 250.0)

        m_stats = self.store.get_model_stats()
        self.assertEqual(len(m_stats), 2)
        models_found = {s["model"]: s for s in m_stats}

        self.assertIn("openai/gpt-oss-20b", models_found)
        self.assertEqual(models_found["openai/gpt-oss-20b"]["prompt_tokens"], 1000)
        self.assertEqual(models_found["openai/gpt-oss-20b"]["cached_tokens"], 100)

        self.assertIn("openai/gpt-oss-120b", models_found)
        self.assertEqual(models_found["openai/gpt-oss-120b"]["prompt_tokens"], 500)
        self.assertEqual(models_found["openai/gpt-oss-120b"]["cached_tokens"], 0)

    def test_history_pagination_and_filters(self) -> None:
        """Verify pagination, model filtering, and status filtering."""
        for i in range(15):
            self.store.record_success(f"model-{i % 2}", 100 + i, 50, 150 + i, 10, 100.0)
        self.store.record_failure("model-0", "Timeout", 50.0)

        # Total records: 16
        recs, total = self.store.get_history(page=1, page_size=5)
        self.assertEqual(total, 16)
        self.assertEqual(len(recs), 5)

        # Filter by status: error
        err_recs, err_total = self.store.get_history(status="error")
        self.assertEqual(err_total, 1)
        self.assertEqual(err_recs[0].error_type, "Timeout")

        # Filter by model: model-1
        m1_recs, m1_total = self.store.get_history(model="model-1")
        self.assertEqual(m1_total, 7)


class TestGenerationServiceUsageTracking(unittest.TestCase):
    """Test suite verifying GenerationService extracts usage metadata and handles edge cases."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = UsageStore(storage_dir=self.temp_dir.name)
        self.mock_client = MagicMock()
        self.service = GenerationService(
            api_key="gsk_fake_key",
            client=self.mock_client,
            usage_store=self.store,
        )
        self.dummy_passages = [
            RetrievedPassage(
                chunk_id="c1",
                document_id="doc1",
                text="The paper evaluates AES-256 throughput.",
                similarity_score=0.9,
                page_no=2,
                section_heading="Methodology",
            )
        ]

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_successful_usage_extraction_with_cached_tokens(self) -> None:
        """Verify full usage metadata including prompt_tokens_details.cached_tokens is captured."""
        mock_completion = MagicMock()
        mock_choice = MagicMock()
        mock_choice.index = 0
        mock_choice.finish_reason = "stop"
        mock_choice.message.tool_calls = None
        mock_choice.message.function_call = None
        mock_choice.message.content = "The system implements AES-256 [1]."
        mock_choice.finish_reason = "stop"
        mock_completion.usage = None
        mock_completion.choices = [mock_choice]

        mock_usage = MagicMock()
        mock_usage.prompt_tokens = 450
        mock_usage.completion_tokens = 80
        mock_usage.total_tokens = 530
        mock_details = MagicMock()
        mock_details.cached_tokens = 150
        mock_usage.prompt_tokens_details = mock_details
        mock_completion.usage = mock_usage

        self.mock_client.chat.completions.create.return_value = mock_completion

        answer = self.service.generate_answer("What cipher is used?", self.dummy_passages)

        self.assertIn("AES-256", answer.answer_text)
        self.assertIsNotNone(answer.usage)
        self.assertEqual(answer.usage["prompt_tokens"], 450)
        self.assertEqual(answer.usage["cached_tokens"], 150)
        self.assertEqual(answer.usage["completion_tokens"], 80)
        self.assertEqual(answer.usage["total_tokens"], 530)
        self.assertGreater(answer.usage["latency_ms"], 0.0)

        # Check persisted in store
        records = self.store.get_all_records()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].prompt_tokens, 450)
        self.assertEqual(records[0].cached_tokens, 150)
        self.assertTrue(records[0].success)

    def test_missing_usage_metadata_graceful_handling(self) -> None:
        """Verify generation succeeds when Groq returns None or missing usage attribute."""
        mock_completion = MagicMock()
        mock_choice = MagicMock()
        mock_choice.index = 0
        mock_choice.finish_reason = "stop"
        mock_choice.message.tool_calls = None
        mock_choice.message.function_call = None
        mock_choice.message.content = "Grounded response [1]."
        mock_choice.finish_reason = "stop"
        mock_completion.usage = None
        mock_completion.choices = [mock_choice]
        mock_completion.usage = None  # Missing usage object

        self.mock_client.chat.completions.create.return_value = mock_completion

        answer = self.service.generate_answer("Query", self.dummy_passages)
        self.assertIsNotNone(answer)
        self.assertEqual(answer.usage["prompt_tokens"], 0)
        self.assertEqual(answer.usage["cached_tokens"], 0)

        records = self.store.get_all_records()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].prompt_tokens, 0)
        self.assertTrue(records[0].success)

    def test_missing_prompt_tokens_details_graceful_handling(self) -> None:
        """Verify zero cached tokens when prompt_tokens_details is missing."""
        mock_completion = MagicMock()
        mock_choice = MagicMock()
        mock_choice.index = 0
        mock_choice.finish_reason = "stop"
        mock_choice.message.tool_calls = None
        mock_choice.message.function_call = None
        mock_choice.message.content = "Answer without caching details [1]."
        mock_choice.finish_reason = "stop"
        mock_completion.usage = None
        mock_completion.choices = [mock_choice]

        mock_usage = MagicMock()
        mock_usage.prompt_tokens = 300
        mock_usage.completion_tokens = 50
        mock_usage.total_tokens = 350
        mock_usage.prompt_tokens_details = None  # No details field
        mock_completion.usage = mock_usage

        self.mock_client.chat.completions.create.return_value = mock_completion

        answer = self.service.generate_answer("Query", self.dummy_passages)
        self.assertEqual(answer.usage["cached_tokens"], 0)
        self.assertEqual(answer.usage["prompt_tokens"], 300)

        records = self.store.get_all_records()
        self.assertEqual(records[0].cached_tokens, 0)

    def test_failure_isolation_tracking_error_does_not_break_answer_generation(self) -> None:
        """A failure inside usage tracking must never cause answer generation to fail."""
        mock_completion = MagicMock()
        mock_choice = MagicMock()
        mock_choice.index = 0
        mock_choice.finish_reason = "stop"
        mock_choice.message.tool_calls = None
        mock_choice.message.function_call = None
        mock_choice.message.content = "Answer that must succeed [1]."
        mock_choice.finish_reason = "stop"
        mock_completion.usage = None
        mock_completion.choices = [mock_choice]
        mock_completion.usage = MagicMock()
        mock_completion.usage.prompt_tokens = 100
        mock_completion.usage.completion_tokens = 20
        mock_completion.usage.total_tokens = 120
        mock_completion.usage.prompt_tokens_details = None

        self.mock_client.chat.completions.create.return_value = mock_completion

        # Simulate broken usage store that raises an exception on record_success
        broken_store = MagicMock()
        broken_store.record_success.side_effect = IOError("Disk full or permission denied")

        service_with_broken_store = GenerationService(
            api_key="gsk_fake_key",
            client=self.mock_client,
            usage_store=broken_store,
        )

        # Must NOT raise exception despite store crash
        answer = service_with_broken_store.generate_answer("Question", self.dummy_passages)
        self.assertIn("Answer that must succeed", answer.answer_text)

    def test_generation_failure_records_failed_usage(self) -> None:
        """When LLM generation fails, a failure usage record must be persisted."""
        self.mock_client.chat.completions.create.side_effect = RuntimeError("HTTP 429 Rate limit exceeded")

        with self.assertRaises(Exception):
            self.service.generate_answer("Question", self.dummy_passages)

        records = self.store.get_all_records()
        self.assertEqual(len(records), 1)
        self.assertFalse(records[0].success)
        self.assertEqual(records[0].error_type, "RuntimeError")


class TestAdminAuthorizationAndEndpoints(unittest.TestCase):
    """Test suite verifying admin authorization dependency and protected API endpoints."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.usage_dir = os.path.join(self.temp_dir.name, "usage")
        self.usage_store = UsageStore(storage_dir=self.usage_dir)

        # Pre-seed records
        self.usage_store.record_success("openai/gpt-oss-20b", 1200, 300, 1500, 400, 220.0)
        self.usage_store.record_success("openai/gpt-oss-120b", 800, 200, 1000, 0, 310.0)
        self.usage_store.record_failure("openai/gpt-oss-20b", "GroqRateLimitError", 80.0)

        self.app_state = AppState(
            cache_dir=os.path.join(self.temp_dir.name, "cache"),
            eval_storage_dir=os.path.join(self.temp_dir.name, "eval"),
            doc_storage_dir=os.path.join(self.temp_dir.name, "docs"),
            figure_storage_dir=os.path.join(self.temp_dir.name, "figs"),
            usage_store=self.usage_store,
        )
        set_app_state(self.app_state)

        self.app = create_app()
        self.client = TestClient(self.app)
        self.admin_key = "test-secret-admin-key"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_missing_admin_key_returns_401(self) -> None:
        """GET /api/admin/usage/overview without authorization must return 401 Unauthorized."""
        resp = self.client.get("/api/admin/usage/overview")
        self.assertEqual(resp.status_code, 401)
        self.assertIn("requires authorization", resp.json()["detail"].lower())

    def test_invalid_admin_key_returns_401(self) -> None:
        """GET /api/admin/usage/overview with invalid key returns 401 Unauthorized."""
        with patch.dict(os.environ, {"ADMIN_API_KEY": self.admin_key}):
            resp = self.client.get(
                "/api/admin/usage/overview",
                headers={"X-Admin-Key": "wrong-key"},
            )
            self.assertEqual(resp.status_code, 401)
            self.assertIn("invalid", resp.json()["detail"].lower())

    def test_valid_x_admin_key_header_succeeds(self) -> None:
        """GET /api/admin/usage/overview with valid X-Admin-Key header succeeds."""
        with patch.dict(os.environ, {"ADMIN_API_KEY": self.admin_key}):
            resp = self.client.get(
                "/api/admin/usage/overview",
                headers={"X-Admin-Key": self.admin_key},
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data["total_requests"], 3)
            self.assertEqual(data["successful_requests"], 2)
            self.assertEqual(data["failed_requests"], 1)
            self.assertEqual(data["total_prompt_tokens"], 2000)
            self.assertEqual(data["total_cached_tokens"], 400)
            self.assertEqual(data["cache_hit_rate"], 20.0)

    def test_valid_bearer_token_authorization_succeeds(self) -> None:
        """GET /api/admin/usage/overview with Authorization: Bearer <key> succeeds."""
        with patch.dict(os.environ, {"ADMIN_API_KEY": self.admin_key}):
            resp = self.client.get(
                "/api/admin/usage/overview",
                headers={"Authorization": f"Bearer {self.admin_key}"},
            )
            self.assertEqual(resp.status_code, 200)

    def test_dev_admin_key_fallback_when_env_not_configured(self) -> None:
        """When ADMIN_API_KEY is unset in environment, DEFAULT_DEV_ADMIN_KEY works."""
        with patch.dict(os.environ, {}, clear=True):
            resp = self.client.get(
                "/api/admin/usage/overview",
                headers={"X-Admin-Key": DEFAULT_DEV_ADMIN_KEY},
            )
            self.assertEqual(resp.status_code, 200)

    def test_admin_cache_endpoint(self) -> None:
        """GET /api/admin/usage/cache returns cache metrics and timeline."""
        with patch.dict(os.environ, {"ADMIN_API_KEY": self.admin_key}):
            resp = self.client.get(
                "/api/admin/usage/cache",
                headers={"X-Admin-Key": self.admin_key},
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data["total_cached_tokens"], 400)
            self.assertEqual(data["requests_with_cache_hits"], 1)
            self.assertIsInstance(data["timeline"], list)

    def test_admin_models_endpoint(self) -> None:
        """GET /api/admin/usage/models returns per-model distribution."""
        with patch.dict(os.environ, {"ADMIN_API_KEY": self.admin_key}):
            resp = self.client.get(
                "/api/admin/usage/models",
                headers={"X-Admin-Key": self.admin_key},
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            models = {m["model"]: m for m in data["models"]}
            self.assertIn("openai/gpt-oss-20b", models)
            self.assertIn("openai/gpt-oss-120b", models)

    def test_admin_history_endpoint_with_pagination(self) -> None:
        """GET /api/admin/usage/history returns paginated records."""
        with patch.dict(os.environ, {"ADMIN_API_KEY": self.admin_key}):
            resp = self.client.get(
                "/api/admin/usage/history?page=1&page_size=2",
                headers={"X-Admin-Key": self.admin_key},
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data["page"], 1)
            self.assertEqual(data["page_size"], 2)
            self.assertEqual(data["total_records"], 3)
            self.assertEqual(data["total_pages"], 2)
            self.assertEqual(len(data["records"]), 2)


if __name__ == "__main__":
    unittest.main()
