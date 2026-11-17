"""Focused regressions for production configuration and critical acceptance gaps."""
from __future__ import annotations

import hashlib
import os
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from src.cloud.settings import ConfigurationError, Settings, frontend_origins, load_environment
from src.cloud.worker import Worker
from src.generation import GenerationService, GenerationValidationError
from src.provider_policy import OperationBudget, ProviderTimeout, call_with_retry, status_failure


def completion(content: str) -> NS:
    return NS(choices=[NS(index=0, message=NS(content=content, tool_calls=None, function_call=None), finish_reason='stop')], usage=None)


def evidence() -> object:
    from src.models import RetrievedPassage
    return RetrievedPassage(chunk_id='c1', document_id='paper.pdf', text='Measured accuracy was 90 percent.',
                            similarity_score=.9, page_no=1, page_numbers=[1], section_heading='Results')


PRODUCTION = {'APP_ENV': 'production', 'FRONTEND_ORIGINS': 'https://researchlens.example',
              'JINA_API_KEY': 'fixture-jina', 'GROQ_API_KEY': 'fixture-groq'}


def production_settings() -> Settings:
    return Settings('https://project.supabase.co', 'public',
                    'postgresql://researchlens_api:fixture@host/postgres?sslmode=verify-full',
                    'postgresql://researchlens_worker:fixture@host/postgres?sslmode=verify-full', 'secret',
                    parser_model_cache=str(Path.cwd() / 'models'),
                    parser_staging_root=str(Path.cwd() / '.cache' / 'parser'), environment='production')


class TestProductionConfiguration(unittest.TestCase):
    def test_production_never_loads_dotenv_even_via_provider_fallback(self) -> None:
        with patch.dict(os.environ, PRODUCTION, clear=True), patch('src.cloud.settings.load_dotenv') as loader:
            load_environment()
            service = GenerationService(api_key=None)
            service.api_key = ''
            self.assertTrue(service.is_configured())
            loader.assert_not_called()

    def test_tls_cors_and_provider_keys_fail_closed(self) -> None:
        with patch.dict(os.environ, PRODUCTION, clear=True):
            settings = production_settings()
            settings.require_api()
            settings.require_worker()
            for mode in ('', 'sslmode=require', 'sslmode=verify-ca', 'sslmode=disable'):
                with self.assertRaises(ConfigurationError):
                    replace(settings, database_url='postgresql://researchlens_api:private@host/postgres?' + mode).require_api()
            for origin in ('', '*', 'http://researchlens.example', 'https://localhost', 'https://researchlens.example/path'):
                with patch.dict(os.environ, {'FRONTEND_ORIGINS': origin}), self.assertRaises(ConfigurationError):
                    frontend_origins()
            for name in ('JINA_API_KEY', 'GROQ_API_KEY'):
                with patch.dict(os.environ, {name: 'YOUR_PLACEHOLDER'}), self.assertRaises(ConfigurationError) as error:
                    settings.require_api()
                self.assertNotIn('YOUR_PLACEHOLDER', str(error.exception))

    def test_production_schema_hidden_health_public_and_auth_required(self) -> None:
        from src.api.main import create_app
        with patch.dict(os.environ, PRODUCTION, clear=True), patch('src.api.main.Settings.from_env', return_value=production_settings()):
            with TestClient(create_app()) as client:
                self.assertEqual(client.get('/api/health').status_code, 200)
                for path in ('/docs', '/redoc', '/openapi.json'):
                    self.assertEqual(client.get(path).status_code, 404)
                for path in ('/api/documents', '/api/admin/usage/overview', '/api/evaluation/records'):
                    self.assertEqual(client.get(path).status_code, 401)
                response = client.options('/api/health', headers={'Origin': 'https://attacker.example', 'Access-Control-Request-Method': 'GET'})
                self.assertNotIn('access-control-allow-origin', response.headers)

    def test_worker_requires_absolute_model_and_staging_paths(self) -> None:
        with patch.dict(os.environ, PRODUCTION, clear=True):
            for change in ({'parser_model_cache': ''}, {'parser_model_cache': 'models'}, {'parser_staging_root': 'tmp'}):
                with self.assertRaises(ConfigurationError):
                    replace(production_settings(), **change).require_worker()

    def test_startup_rejects_incomplete_production(self) -> None:
        from src.api.main import create_app
        with patch.dict(os.environ, PRODUCTION, clear=True), self.assertRaises(ConfigurationError):
            with TestClient(create_app()):
                self.fail('Unconfigured production started')

    def test_api_shutdown_closes_initialized_clients_and_pool_even_on_error(self) -> None:
        from src.api.main import create_app
        from src.cloud.runtime import get_runtime
        get_runtime.cache_clear()
        runtime = MagicMock()
        try:
            with patch('src.cloud.runtime.Runtime', return_value=runtime):
                get_runtime()
            with TestClient(create_app()):
                pass
            runtime.db.close.assert_called_once()
            runtime.figure_storage.close.assert_called_once()
            self.assertEqual(get_runtime.cache_info().currsize, 0)
        finally:
            get_runtime.cache_clear()


class TestDeploymentAcceptance(unittest.TestCase):
    def test_long_retry_after_exhausts_deadline_without_early_retry(self) -> None:
        for status in (429, 503):
            failure = status_failure(status, {'retry-after': '120'})
            self.assertEqual(failure.retry_after, 120)
            call = MagicMock(side_effect=failure)
            with patch.object(OperationBudget, 'sleep') as sleep, self.assertRaises(ProviderTimeout):
                call_with_retry(call, OperationBudget.start(60))
            call.assert_called_once()
            sleep.assert_not_called()

    def test_uncited_generation_fails_but_full_refusal_remains_usable(self) -> None:
        client = MagicMock()
        service = GenerationService(client=client)
        client.chat.completions.create.return_value = completion('Accuracy was 90 percent.')
        with self.assertRaises(GenerationValidationError) as error:
            service.generate_answer('Accuracy?', [evidence()])
        self.assertEqual(error.exception.code, 'uncited_answer')
        client.chat.completions.create.return_value = completion('The provided passages do not contain sufficient information.')
        self.assertTrue(service.generate_answer('Accuracy?', [evidence()]).is_insufficient_evidence)
        client.chat.completions.create.return_value = completion('Accuracy was 99 percent. The provided passages do not contain sufficient information about speed.')
        result = service.generate_answer('Accuracy?', [evidence()])
        self.assertTrue(result.is_insufficient_evidence)
        self.assertNotIn('99 percent', result.answer_text)

    def test_malformed_source_pages_are_never_coerced_to_page_one(self) -> None:
        from src.extractor import _extract_provenance
        for page in (None, True, '1', 1.9):
            result = _extract_provenance(NS(prov=[NS(page_no=page, bbox=None, charspan=None)]))
            self.assertEqual(result[0].page_no, 0)

    def test_source_download_checks_registered_hash_and_size(self) -> None:
        from src.api.auth import Principal
        from src.cloud.repository import CloudState
        runtime = MagicMock()
        uid, doc = '12345678-1234-1234-1234-123456789abc', '22345678-1234-1234-1234-123456789abc'
        state = CloudState(runtime, Principal(uid, 'fixture', {}, {'role': 'USER', 'is_active': True}))
        source = b'%PDF-fixture'
        row = {'source_bucket': 'research-pdfs', 'source_key': 'fixture', 'size_bytes': len(source), 'sha256': hashlib.sha256(source).hexdigest()}
        with patch.object(state, 'row', return_value={'id': doc}), patch('src.cloud.repository.Database.call', return_value=row), patch('src.cloud.repository.Storage') as storage:
            storage.return_value.get.return_value = source
            self.assertEqual(state.read_pdf(doc), source)
            for changed in (source + b'!', b'%PDF-changed'):
                storage.return_value.get.return_value = changed
                with self.assertRaises(HTTPException) as error:
                    state.read_pdf(doc)
                self.assertEqual(error.exception.status_code, 503)

    def test_worker_closes_resources_when_startup_cleanup_fails(self) -> None:
        worker = Worker.__new__(Worker)
        worker.settings, worker.db, worker.storage, worker.embeddings = production_settings(), MagicMock(), MagicMock(), MagicMock()
        worker.stop = threading.Event()
        with patch('src.cloud.worker.cleanup_staging', side_effect=OSError('fixture')), self.assertRaises(OSError):
            worker.run()
        worker.db.close.assert_called_once()
        worker.storage.close.assert_called_once()
        worker.embeddings._client.close.assert_called_once()

