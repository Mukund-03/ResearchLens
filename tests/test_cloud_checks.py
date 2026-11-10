"""Live diagnostic probes remain read-only and their reports omit private data."""
from __future__ import annotations

import json
import unittest
from unittest.mock import MagicMock, patch

from src.cloud.check import live_checks
from src.cloud.settings import Settings


class TestCloudChecks(unittest.TestCase):
    def test_auth_and_storage_are_checked_even_when_database_urls_are_placeholders(self) -> None:
        settings = Settings('https://project.supabase.co', 'public',
                            'postgresql://researchlens_api.PROJECT_REF:URL_ENCODED_PASSWORD@SESSION_POOLER_HOST:5432/postgres',
                            'postgresql://researchlens_worker.PROJECT_REF:URL_ENCODED_PASSWORD@SESSION_POOLER_HOST:5432/postgres', 'secret')
        auth = MagicMock()
        auth.json.return_value = {'external': {'email': True, 'google': True}, 'mailer_autoconfirm': False}
        users = MagicMock()
        users.json.return_value = {'users': [{'id': 'do-not-expose', 'email': 'private@example.test',
                                            'email_confirmed_at': 'verified', 'identities': [{'provider': 'google'}]},
                                            {'id': 'do-not-expose', 'identities': None, 'app_metadata': {'providers': ['google']}}]}
        with patch('src.cloud.check.Database') as database, patch('src.cloud.check.httpx.Client') as client, patch('src.cloud.check.Storage') as storage:
            client.return_value.__enter__.return_value.get.side_effect = [auth, users]
            def bucket_response(method: str, path: str) -> MagicMock:
                self.assertEqual(method, 'GET')
                result = MagicMock()
                result.json.return_value = {'public': False, 'file_size_limit': {'research-pdfs': 50_000_000,
                                            'research-assets': 10_000_000, 'profile-avatars': 2_000_000}[path.split('/')[-1]]}
                return result
            storage.return_value.request.side_effect = bucket_response
            result = live_checks(settings)
            database.assert_not_called()
        self.assertFalse(result['api_database']['ok'])
        self.assertFalse(result['worker_database']['ok'])
        self.assertTrue(result['auth']['ok'])
        self.assertEqual(result['auth_accounts']['google_account_count'], 2)
        self.assertTrue(result['research-pdfs']['ok'])
        serialized = json.dumps(result)
        self.assertNotIn('private@example.test', serialized)
        self.assertNotIn('do-not-expose', serialized)
        self.assertNotIn('URL_ENCODED_PASSWORD', serialized)
