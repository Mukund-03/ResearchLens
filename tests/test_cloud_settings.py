"""Configuration errors must be actionable without disclosing credentials."""
from __future__ import annotations

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.cloud.check import local_checks
from src.cloud.runtime import get_runtime
from src.cloud.settings import ConfigurationError, Settings


ENV = {'SUPABASE_URL': 'https://project.supabase.co', 'SUPABASE_PUBLISHABLE_KEY': 'test-public',
       'DATABASE_URL': 'postgresql://researchlens_api.project:test-api-password@host:5432/postgres',
       'WORKER_DATABASE_URL': 'postgresql://researchlens_worker.project:test-worker-password@host:5432/postgres',
       'SUPABASE_SECRET_KEY': 'test-secret'}


class TestSettings(unittest.TestCase):
    def test_project_root_environment_is_loaded_without_overwriting_process_values(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '.env').write_text('\n'.join(f'{key}={value}' for key, value in ENV.items()), encoding='utf-8')
            with patch('src.cloud.settings.PROJECT_ROOT', root), patch.dict(os.environ, {'SUPABASE_SECRET_KEY': 'host-secret'}, clear=True):
                settings = Settings.from_env()
                settings.require_api()
                settings.require_worker()
                self.assertEqual(settings.secret_key, 'host-secret')
                self.assertEqual(settings.worker_database_url, ENV['WORKER_DATABASE_URL'])

    def test_example_is_never_loaded_and_missing_names_are_reported(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '.env.example').write_text('\n'.join(f'{key}={value}' for key, value in ENV.items()), encoding='utf-8')
            with patch('src.cloud.settings.PROJECT_ROOT', root), patch.dict(os.environ, {}, clear=True):
                settings = Settings.from_env()
                with self.assertRaises(ConfigurationError) as result:
                    settings.require_worker()
                self.assertIn('WORKER_DATABASE_URL', str(result.exception))
                self.assertIn('.env.example is not loaded', str(result.exception))
                self.assertNotIn('test-secret', str(result.exception))

    def test_api_requires_storage_secret_but_does_not_require_worker_credentials(self) -> None:
        settings = Settings(ENV['SUPABASE_URL'], 'public', ENV['DATABASE_URL'], '', 'secret')
        settings.require_api()
        with self.assertRaises(ConfigurationError):
            Settings(ENV['SUPABASE_URL'], 'public', ENV['DATABASE_URL'], '', '').require_api()

    def test_readonly_database_probe_can_validate_credentials_during_secret_rotation(self) -> None:
        settings = Settings(ENV['SUPABASE_URL'], 'public', ENV['DATABASE_URL'], ENV['WORKER_DATABASE_URL'], '')
        settings.require_database()
        settings.require_database(worker=True)
        with self.assertRaises(ConfigurationError):
            settings.require_worker()

    def test_wrong_or_owner_logins_and_credential_bearing_project_urls_fail_safely(self) -> None:
        for url in ('postgresql://postgres:do-not-expose@host:5432/postgres',
                    'postgresql://researchlens_worker.project:do-not-expose@host:5432/postgres',
                    'postgresql://researchlens_api.project:do-not-expose@host:bad-port/postgres'):
            with self.assertRaises(ConfigurationError) as result:
                Settings(ENV['SUPABASE_URL'], 'public', url, '', 'secret').require_api()
            self.assertNotIn('do-not-expose', str(result.exception))
        with self.assertRaises(ConfigurationError) as result:
            Settings('https://user:do-not-expose@project.supabase.co', 'public', ENV['DATABASE_URL'], '', 'secret').require_api()
        self.assertNotIn('do-not-expose', str(result.exception))

    def test_settings_repr_does_not_reveal_credentials(self) -> None:
        settings = Settings(ENV['SUPABASE_URL'], 'test-publishable', ENV['DATABASE_URL'], ENV['WORKER_DATABASE_URL'], 'test-secret')
        for value in ('test-publishable', 'test-api-password', 'test-worker-password', 'test-secret'):
            self.assertNotIn(value, repr(settings))

    def test_copied_example_connection_placeholders_are_reported_before_connecting(self) -> None:
        settings = Settings(ENV['SUPABASE_URL'], 'public',
                     'postgresql://researchlens_api.PROJECT_REF:URL_ENCODED_PASSWORD@SESSION_POOLER_HOST:5432/postgres', '', 'secret')
        with self.assertRaises(ConfigurationError) as result:
            settings.require_api()
        self.assertIn('Replace the example placeholders in: DATABASE_URL', str(result.exception))

    def test_frontend_dot_env_is_supported_without_creating_or_overwriting_files(self) -> None:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            values = f"VITE_SUPABASE_URL={ENV['SUPABASE_URL']}\nVITE_SUPABASE_PUBLISHABLE_KEY=public\nVITE_API_BASE_URL=http://localhost:8000\n"
            (root / '.env').write_text(values, encoding='utf-8')
            settings = Settings(ENV['SUPABASE_URL'], 'public', ENV['DATABASE_URL'], ENV['WORKER_DATABASE_URL'], 'secret')
            self.assertTrue(local_checks(settings, root)['frontend']['ok'])
            self.assertEqual((root / '.env').read_text(encoding='utf-8'), values)
            (root / '.env.local').write_text('VITE_SUPABASE_PUBLISHABLE_KEY=other-project\n', encoding='utf-8')
            self.assertFalse(local_checks(settings, root)['frontend']['ok'])

    def test_missing_runtime_configuration_returns_actionable_503(self) -> None:
        from fastapi import HTTPException
        get_runtime.cache_clear()
        try:
            with patch('src.cloud.settings.load_environment'), patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(HTTPException) as result:
                    get_runtime()
            self.assertEqual(result.exception.status_code, 503)
            self.assertIn('backend configuration is incomplete', result.exception.detail)
            self.assertNotIn('DATABASE_URL', result.exception.detail)
        finally:
            get_runtime.cache_clear()
