"""Restricted database identity boundary, entirely offline."""
from __future__ import annotations

import unittest
import hashlib
import os
import ssl
from unittest.mock import MagicMock, patch
from src.cloud.database import Database
from src.cloud.database import (DatabaseConfigurationError, DatabaseConnectionFailure,
                                DatabaseUnavailable, RuntimeConnection, SUPABASE_CA, connection_options)
from psycopg_pool import PoolTimeout
from psycopg import OperationalError


class TestDatabaseIdentity(unittest.TestCase):
    def database(self, name: str = 'researchlens_api', bypass: bool = False) -> tuple[Database, MagicMock]:
        with patch('src.cloud.database.ConnectionPool') as factory:
            db = Database('postgresql://unused')
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = {'name': name, 'rolsuper': False, 'rolbypassrls': bypass}
        db.pool.closed = False
        db.pool.connection.return_value.__enter__.return_value = conn
        return db, conn

    def test_verified_subject_is_transaction_local_and_parameterized(self) -> None:
        db, conn = self.database()
        uid = '12345678-1234-1234-1234-123456789abc'
        with db.transaction(uid):
            pass
        settings = conn.execute.call_args_list[1]
        self.assertIn('true', settings.args[0])
        self.assertIn(uid, settings.args[1][0])
        self.assertNotIn(uid, settings.args[0])
        conn.transaction.assert_called_once()

    def test_privileged_or_wrong_login_fails_closed(self) -> None:
        for name, bypass in [('postgres', False), ('researchlens_api', True)]:
            db, _ = self.database(name, bypass)
            with self.assertRaises(RuntimeError):
                with db.transaction('12345678-1234-1234-1234-123456789abc'):
                    self.fail('Privileged connection accepted')

    def test_invalid_subject_cannot_reach_database(self) -> None:
        db, conn = self.database()
        with self.assertRaises(ValueError):
            with db.transaction("attacker'; select 1"):
                pass
        conn.execute.assert_not_called()

    def test_identity_is_not_reused_for_worker_transaction(self) -> None:
        db, conn = self.database()
        with db.transaction('12345678-1234-1234-1234-123456789abc'):
            pass
        with db.transaction():
            pass
        self.assertEqual(conn.execute.call_args_list[-1].args[1], ('{}',))

    def test_connection_failures_have_safe_errors_without_connection_credentials(self) -> None:
        for error in (PoolTimeout('connection string contains do-not-expose'), OperationalError('do-not-expose')):
            db, _ = self.database()
            db.pool.connection.side_effect = error
            with self.assertRaises(DatabaseUnavailable) as result:
                with db.transaction():
                    self.fail('Unavailable connection was accepted')
            self.assertNotIn('do-not-expose', str(result.exception))

    def test_schema_ownership_privilege_flags_and_postgres_session_are_rejected(self) -> None:
        for changes in ({'login': 'postgres'}, {'rolsuper': True}, {'rolcreaterole': True},
                        {'rolcreatedb': True}, {'owns_schema': True}, {'owns_tables': True}):
            db, conn = self.database()
            conn.execute.return_value.fetchone.return_value.update(changes)
            with self.assertRaises(DatabaseConfigurationError):
                with db.transaction():
                    self.fail('Unsafe runtime role was accepted')


class TestDatabaseConnections(unittest.TestCase):
    url = 'postgresql://researchlens_api.project:private-password@aws-0-region.pooler.supabase.com:5432/postgres?sslmode=verify-full'

    def test_verified_supabase_connection_has_a_public_trust_root_on_windows_and_linux(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            options = connection_options(self.url)
        self.assertEqual(options['sslrootcert'], str(SUPABASE_CA))
        self.assertNotIn('sslmode', options)
        self.assertIsNone(options['prepare_threshold'])
        self.assertEqual(options['connect_timeout'], 10)
        # The shipped public CA must be a usable certificate, never a private key.
        context = ssl.create_default_context(cafile=str(SUPABASE_CA))
        self.assertGreaterEqual(context.cert_store_stats()['x509_ca'], 1)
        certificate = SUPABASE_CA.read_bytes()
        self.assertNotIn(b'PRIVATE KEY', certificate)
        self.assertEqual(hashlib.sha256(certificate).hexdigest(),
                         '700723581420dd1ac98fd7e9ac529f0ef210eadcaf87fc868a3ad7d114c2f3b7')

    def test_operator_tls_settings_and_timeouts_are_not_overridden(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            explicit = connection_options(self.url + '&sslrootcert=custom-ca.crt&connect_timeout=7')
            unverified = connection_options(self.url.replace('verify-full', 'require'))
            local = connection_options(self.url.replace('aws-0-region.pooler.supabase.com', 'localhost'))
        with patch.dict(os.environ, {'PGSSLROOTCERT': 'operator-ca.crt'}, clear=True):
            environment = connection_options(self.url)
        for options in (explicit, unverified, local, environment):
            self.assertNotIn('sslrootcert', options)
        self.assertNotIn('connect_timeout', explicit)

    def test_pool_retry_errors_are_sanitized_before_the_pool_can_log_them(self) -> None:
        cases = (
            ('root certificate file "private-path" does not exist: private-password', 'missing_ca'),
            ('FATAL: (XX000) Unsupported or invalid secret format private-password', 'role_password_format'),
            ('password authentication failed for user "private-user": private-password', 'password_rejected'),
            ('certificate verify failed: private-password', 'invalid_certificate'),
            ('unrecognized error containing private-password', 'unavailable'),
        )
        for message, expected in cases:
            with self.subTest(expected=expected), patch('src.cloud.database.Connection.connect', side_effect=OperationalError(message)):
                with self.assertRaises(DatabaseConnectionFailure) as result:
                    RuntimeConnection.connect(self.url)
            self.assertEqual(result.exception.code, expected)
            for private in ('private-password', 'private-user', 'private-path'):
                self.assertNotIn(private, str(result.exception))
                self.assertNotIn(private, repr(result.exception))
