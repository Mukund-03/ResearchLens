"""Safe database diagnostics and fenced vector retries, entirely offline."""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import threading
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from psycopg import InterfaceError, OperationalError, errors
from psycopg_pool import PoolTimeout

from src.cloud.database import (DatabaseConnectionFailure, DatabaseFailure, DatabaseUnavailable,
                                RuntimeConnection, database_error_metadata)
from src.observability import ingestion_error_message, safe_event
from src.provider_policy import operation_budget
from tests import test_cloud_database as db_fixtures
from tests import test_cloud_persistence as worker_fixtures
from tests import test_ingestion_regression as ingestion_fixtures


PRIVATE = 'private-document-vector-credential-sentinel'


class TestDatabaseDiagnostics(unittest.TestCase):
    def test_transient_sqlstates_retain_class_category_phase_and_elapsed(self) -> None:
        cases = ((errors.QueryCanceled, '57014', 'statement_cancelled'),
                 (errors.LockNotAvailable, '55P03', 'lock_unavailable'),
                 (errors.DeadlockDetected, '40P01', 'deadlock'),
                 (errors.SerializationFailure, '40001', 'serialization_failure'),
                 (errors.ConnectionFailure, '08006', 'connection_failed'))
        for cls, state, category in cases:
            with self.subTest(exception=cls.__name__):
                db, _ = db_fixtures.TestDatabaseIdentity().database()
                with (patch.object(db, 'call', side_effect=cls(PRIVATE)),
                      patch('src.cloud.database.time.monotonic', side_effect=[10.0, 12.5]),
                      self.assertRaises(DatabaseUnavailable) as caught):
                    db.rpc('job_vectors')
                failure = caught.exception
                self.assertEqual(failure.original_error_type, cls.__name__)
                self.assertEqual(failure.original_sqlstate, state)
                self.assertEqual(failure.category, category)
                self.assertEqual(failure.code, 'database_' + category)
                self.assertEqual(failure.phase, 'rpc_execution')
                self.assertEqual(failure.elapsed, 2.5)
                self.assertEqual(failure.database_operation, 'database.job_vectors')
                self.assertTrue(failure.retryable)

    def test_connection_pool_setup_rpc_and_commit_phases(self) -> None:
        for phase in ('connection_acquisition', 'transaction_setup', 'rpc_execution', 'commit'):
            with self.subTest(phase=phase):
                db, conn = db_fixtures.TestDatabaseIdentity().database()
                db.call = lambda *args: None
                failure = PoolTimeout(PRIVATE) if phase == 'connection_acquisition' else OperationalError(PRIVATE)
                if phase == 'connection_acquisition': db.pool.connection.side_effect = failure
                elif phase == 'transaction_setup': conn.execute.side_effect = failure
                elif phase == 'rpc_execution': db.call = lambda *args: self.raise_error(failure)
                else: conn.transaction.return_value.__exit__.side_effect = failure
                with self.assertRaises(DatabaseUnavailable) as caught:
                    db.rpc('job_vectors')
                self.assertEqual(caught.exception.phase, phase)
                self.assertTrue(caught.exception.retryable)
                self.assertGreaterEqual(caught.exception.elapsed, 0)

    @staticmethod
    def raise_error(error: BaseException) -> None:
        raise error

    def test_permanent_errors_are_sanitized_and_not_retryable(self) -> None:
        for cls in (errors.CheckViolation, errors.InvalidTextRepresentation, errors.UndefinedFunction,
                    errors.InsufficientPrivilege, errors.InvalidPassword, errors.ProtocolViolation,
                    errors.RaiseException):
            with self.subTest(exception=cls.__name__):
                db, _ = db_fixtures.TestDatabaseIdentity().database()
                with patch.object(db, 'call', side_effect=cls(PRIVATE)), self.assertRaises(DatabaseFailure) as caught:
                    db.rpc('job_vectors')
                failure = caught.exception
                self.assertFalse(failure.retryable)
                self.assertEqual(failure.original_sqlstate, cls.sqlstate)
                self.assertEqual(failure.original_error_type, cls.__name__)
                self.assertTrue(failure.code.startswith('database_'))
                self.assertNotIn(PRIVATE, str(failure))
                self.assertNotIn(PRIVATE, repr(failure))
        self.assertEqual(DatabaseFailure(errors.RaiseException('')).category, 'validation_failed')

    def test_safe_metadata_is_logged_without_raw_diagnostics(self) -> None:
        for cls in (errors.QueryCanceled, errors.CheckViolation):
            db, _ = db_fixtures.TestDatabaseIdentity().database()
            try:
                with patch.object(db, 'call', side_effect=cls(PRIVATE)):
                    db.rpc('job_vectors', (PRIVATE,))
            except DatabaseFailure as failure:
                with self.assertLogs('database.privacy', level='ERROR') as captured:
                    safe_event(logging.getLogger('database.privacy'), 'ingestion_failed', level=logging.ERROR,
                               code=failure.code, error_message=ingestion_error_message(failure),
                               **database_error_metadata(failure), sql_parameters=PRIVATE, vectors=PRIVATE)
            self.assertNotIn(PRIVATE, captured.output[0])
            self.assertIn('db_error_type=' + cls.__name__, captured.output[0])
            self.assertIn('db_sqlstate=' + cls.sqlstate, captured.output[0])
            self.assertIn('db_phase=rpc_execution', captured.output[0])
            self.assertIn('db_duration=', captured.output[0])

    def test_failed_rollback_does_not_mask_permanent_rpc_error(self) -> None:
        db, conn = db_fixtures.TestDatabaseIdentity().database()
        conn.transaction.return_value.__exit__.side_effect = OperationalError(PRIVATE)
        with patch.object(db, 'call', side_effect=errors.CheckViolation(PRIVATE)), self.assertRaises(DatabaseFailure) as caught:
            db.rpc('job_vectors')
        self.assertEqual(caught.exception.original_sqlstate, '23514')
        self.assertEqual(caught.exception.original_error_type, 'CheckViolation')
        self.assertFalse(caught.exception.retryable)

    def test_failed_rollback_does_not_mask_application_validation_error(self) -> None:
        db, conn = db_fixtures.TestDatabaseIdentity().database()
        conn.transaction.return_value.__exit__.side_effect = OperationalError(PRIVATE)
        with patch.object(db, 'call', side_effect=ValueError('controlled validation failure')), self.assertRaises(ValueError):
            db.rpc('job_vectors')

    def test_connection_sanitizer_preserves_original_metadata_and_rejects_permanent_config(self) -> None:
        with patch('src.cloud.database.Connection.connect', side_effect=errors.InvalidPassword(PRIVATE)):
            with self.assertRaises(DatabaseConnectionFailure) as caught:
                RuntimeConnection.connect('postgresql://unused')
        db, _ = db_fixtures.TestDatabaseIdentity().database()
        db.pool.connection.side_effect = caught.exception
        with self.assertRaises(DatabaseUnavailable) as wrapped:
            db.rpc('job_vectors')
        self.assertEqual(wrapped.exception.original_error_type, 'InvalidPassword')
        self.assertEqual(wrapped.exception.original_sqlstate, '28P01')
        self.assertFalse(wrapped.exception.retryable)
        for category in ('missing_ca', 'invalid_certificate', 'role_password_format', 'pooler_tenant'):
            self.assertFalse(DatabaseUnavailable(DatabaseConnectionFailure(category)).retryable)
        self.assertTrue(DatabaseUnavailable(InterfaceError(PRIVATE)).retryable)
        self.assertFalse(DatabaseUnavailable().retryable)

    def test_existing_http_validation_mappings_are_preserved_with_metadata(self) -> None:
        cases = (('Ingestion queue quota exceeded', 429, 'queue_quota'),
                 ('Database quota exceeded', 413, 'resource_quota'),
                 ('Document unavailable', 404, 'resource_unavailable'),
                 ('Invalid lifecycle transition', 409, 'lifecycle_conflict'))
        for message, status, category in cases:
            with self.subTest(category=category):
                db, _ = db_fixtures.TestDatabaseIdentity().database()
                with patch.object(db, 'call', side_effect=errors.RaiseException(message)), self.assertRaises(HTTPException) as caught:
                    db.rpc('job_vectors')
                self.assertEqual(caught.exception.status_code, status)
                self.assertEqual(caught.exception.code, 'database_' + category)
                self.assertEqual(database_error_metadata(caught.exception)['db_sqlstate'], 'P0001')
                if status == 429: self.assertEqual(caught.exception.headers['Retry-After'], '60')


class VectorRetryHarness:
    """Emulate lease-fenced SQL writes, including ambiguous client acknowledgements."""
    def __init__(self) -> None:
        _, self.snapshot = worker_fixtures.fixture()
        self.snapshot['revision']['state'] = 'building'
        self.vectors = [json.loads(row['embedding']) for row in self.snapshot['chunks']]
        for row in self.snapshot['chunks']: row['embedding'] = None
        self.worker = worker_fixtures.TestWorkerRecovery().worker()
        self.worker.embeddings.embed_documents.return_value = self.vectors
        self.job = {'id': worker_fixtures.DOC, 'lease_token': worker_fixtures.REV, 'owner_id': worker_fixtures.UID}
        self.outcomes: list[tuple[BaseException, int]] = []
        self.writes: list[list[str]] = []
        self.events: list[str] = []
        self.lease_valid = True
        self.after_failure = lambda: None
        self.before_retry_write = lambda: None
        self.snapshot_failures: list[BaseException] = []
        self.worker.db.rpc.side_effect = self.rpc

    def rpc(self, name: str, args: tuple = ()) -> dict | None:
        self.events.append(name)
        if name == 'job_snapshot':
            if not self.lease_valid:
                raise DatabaseFailure(errors.RaiseException('Job lease lost'), 'rpc_execution')
            if self.writes and self.snapshot_failures: raise self.snapshot_failures.pop(0)
            return copy.deepcopy(self.snapshot)
        if name == 'job_vectors':
            if self.writes: self.before_retry_write()
            if not self.lease_valid:
                raise DatabaseFailure(errors.RaiseException('Job lease lost'), 'rpc_execution')
            assert args[1] == self.job['lease_token']
            assert args[2] == self.snapshot['revision']['id']
            payload = args[3].obj
            assert 0 < len(payload) <= 50
            self.writes.append([item['chunk_id'] for item in payload])
            outcome = self.outcomes.pop(0) if self.outcomes else None
            count = outcome[1] if outcome else len(payload)
            for item in payload[:count]:
                row = next(row for row in self.snapshot['chunks'] if row['chunk_id'] == item['chunk_id'])
                assert row['embedding'] is None, 'Existing vectors must never be overwritten'
                row['embedding'] = item['vector']
            if outcome:
                self.after_failure()
                raise outcome[0]
        if name == 'job_publish':
            assert all(row['embedding'] is not None for row in self.snapshot['chunks'])
        return None

    def run(self) -> None:
        with patch('src.provider_policy.OperationBudget.sleep'):
            self.worker.ingest(self.job)


class TestVectorPersistenceRetry(unittest.TestCase):
    def test_each_transient_failure_reuses_jina_batch_and_asset_validation(self) -> None:
        for cls in (errors.QueryCanceled, errors.LockNotAvailable, errors.DeadlockDetected,
                    errors.SerializationFailure, errors.ConnectionFailure, OperationalError, PoolTimeout):
            with self.subTest(exception=cls.__name__):
                harness = VectorRetryHarness()
                harness.outcomes = [(DatabaseUnavailable(cls(PRIVATE), 'rpc_execution'), 0)]
                with patch.object(harness.worker, 'ensure_assets', wraps=harness.worker.ensure_assets) as assets:
                    harness.run()
                harness.worker.embeddings.embed_documents.assert_called_once()
                assets.assert_called_once()
                self.assertEqual(len(harness.writes), 2)
                self.assertEqual(harness.writes[0], harness.writes[1])
                self.assertIn('job_publish', harness.events)
                self.assertNotIn('job_fail', harness.events)
                first = harness.events.index('job_vectors')
                self.assertEqual(harness.events[first:first + 3], ['job_vectors', 'job_snapshot', 'job_vectors'])

    def test_lost_commit_acknowledgement_reconciles_some_or_all_vectors(self) -> None:
        for committed in ('some', 'all'):
            with self.subTest(committed=committed):
                harness = VectorRetryHarness()
                count = 1 if committed == 'some' else len(harness.vectors)
                harness.outcomes = [(DatabaseUnavailable(errors.ConnectionFailure(PRIVATE), 'commit'), count)]
                harness.run()
                harness.worker.embeddings.embed_documents.assert_called_once()
                self.assertEqual(len(harness.writes), 2 if committed == 'some' else 1)
                if committed == 'some': self.assertEqual(harness.writes[1], harness.writes[0][1:])
                self.assertIn('job_publish', harness.events)
                self.assertNotIn('job_fail', harness.events)

    def test_partial_checkpoint_before_generation_and_after_failure_is_never_overwritten(self) -> None:
        harness = VectorRetryHarness()
        saved = json.dumps(harness.vectors[0])
        harness.snapshot['chunks'][0]['embedding'] = saved
        harness.worker.embeddings.embed_documents.return_value = harness.vectors[1:]
        harness.outcomes = [(DatabaseUnavailable(errors.ConnectionFailure(PRIVATE), 'commit'), 1)]
        harness.run()
        harness.worker.embeddings.embed_documents.assert_called_once()
        self.assertEqual(harness.snapshot['chunks'][0]['embedding'], saved)
        self.assertNotIn(harness.snapshot['chunks'][0]['chunk_id'], harness.writes[0])
        self.assertEqual(harness.writes[1], harness.writes[0][1:])
        self.assertIn('job_publish', harness.events)

    def test_lost_commit_ack_on_last_write_is_reconciled_without_fourth_write(self) -> None:
        harness = VectorRetryHarness()
        harness.outcomes = [(DatabaseUnavailable(errors.DeadlockDetected(PRIVATE), 'rpc_execution'), 0)] * 2
        harness.outcomes.append((DatabaseUnavailable(errors.ConnectionFailure(PRIVATE), 'commit'), len(harness.vectors)))
        harness.run()
        self.assertEqual(len(harness.writes), 3)
        self.assertIn('job_publish', harness.events)
        self.assertNotIn('job_fail', harness.events)
        harness.worker.embeddings.embed_documents.assert_called_once()

    def test_permanent_failures_do_not_retry_or_reembed(self) -> None:
        for cls in (errors.CheckViolation, errors.InvalidTextRepresentation, errors.RaiseException, errors.InvalidPassword):
            with self.subTest(exception=cls.__name__):
                harness = VectorRetryHarness()
                harness.outcomes = [(DatabaseFailure(cls(PRIVATE), 'rpc_execution'), 0)]
                with self.assertLogs('src.cloud.worker', level='ERROR') as captured: harness.run()
                self.assertEqual(len(harness.writes), 1)
                harness.worker.embeddings.embed_documents.assert_called_once()
                self.assertIn('job_fail', harness.events)
                self.assertNotIn('job_publish', harness.events)
                self.assertIn('code=database_', captured.output[0])
                self.assertNotIn('ingestion_validation_failed', captured.output[0])
                self.assertNotIn(PRIVATE, captured.output[0])

    def test_lease_loss_before_retry_prevents_another_write(self) -> None:
        harness = VectorRetryHarness()
        harness.outcomes = [(DatabaseUnavailable(errors.DeadlockDetected(PRIVATE)), 0)]
        harness.after_failure = lambda: setattr(harness, 'lease_valid', False)
        harness.run()
        self.assertEqual(len(harness.writes), 1)
        self.assertNotIn('job_publish', harness.events)
        harness.worker.embeddings.embed_documents.assert_called_once()

    def test_revision_chunk_input_or_asset_metadata_change_aborts_retry(self) -> None:
        for change in ('revision', 'state', 'chunk', 'input_hash', 'asset'):
            with self.subTest(change=change):
                harness = VectorRetryHarness()
                harness.outcomes = [(DatabaseUnavailable(errors.SerializationFailure(PRIVATE)), 0)]
                def mutate() -> None:
                    if change == 'revision': harness.snapshot['revision']['id'] = worker_fixtures.UID
                    elif change == 'state': harness.snapshot['revision']['state'] = 'ready'
                    elif change == 'chunk': harness.snapshot['chunks'][0]['text'] = 'changed fixture'
                    elif change == 'input_hash': harness.snapshot['chunks'][0]['embedding_input_hash'] = 'changed'
                    else: harness.snapshot['elements'][0]['asset_sha256'] = 'changed'
                harness.after_failure = mutate
                with self.assertLogs('src.cloud.worker', level='ERROR') as captured: harness.run()
                self.assertEqual(len(harness.writes), 1)
                self.assertNotIn('job_publish', harness.events)
                self.assertIn('code=database_checkpoint_mismatch', captured.output[-1])

    def test_lease_loss_between_reconciliation_and_write_is_fenced_by_sql(self) -> None:
        harness = VectorRetryHarness()
        harness.outcomes = [(DatabaseUnavailable(errors.DeadlockDetected(PRIVATE)), 0)]
        harness.before_retry_write = lambda: setattr(harness, 'lease_valid', False)
        harness.run()
        self.assertEqual(len(harness.writes), 1)
        self.assertNotIn('job_publish', harness.events)
        harness.worker.embeddings.embed_documents.assert_called_once()

    def test_permanent_reconciliation_error_does_not_retry_or_write(self) -> None:
        harness = VectorRetryHarness()
        harness.outcomes = [(DatabaseUnavailable(errors.ConnectionFailure(PRIVATE)), 0)]
        harness.snapshot_failures = [DatabaseFailure(errors.InsufficientPrivilege(PRIVATE))]
        harness.run()
        self.assertEqual(len(harness.writes), 1)
        self.assertEqual(harness.events.count('job_snapshot'), 2)
        self.assertNotIn('job_publish', harness.events)

    def test_reconciliation_failure_is_bounded_and_never_uses_stale_checkpoint(self) -> None:
        harness = VectorRetryHarness()
        harness.outcomes = [(DatabaseUnavailable(PoolTimeout(PRIVATE)), 0)]
        harness.snapshot_failures = [DatabaseUnavailable(PoolTimeout(PRIVATE))] * 2
        harness.run()
        self.assertEqual(len(harness.writes), 1)
        self.assertEqual(harness.events.count('job_snapshot'), 3)
        self.assertIn('job_fail', harness.events)
        harness.worker.embeddings.embed_documents.assert_called_once()

    def test_write_retries_are_bounded_and_fall_back_to_existing_job_failure(self) -> None:
        harness = VectorRetryHarness()
        harness.outcomes = [(DatabaseUnavailable(errors.QueryCanceled(PRIVATE)), 0)] * 4
        harness.run()
        self.assertEqual(len(harness.writes), 3)
        self.assertEqual(harness.events.count('job_fail'), 1)
        self.assertNotIn('job_publish', harness.events)
        harness.worker.embeddings.embed_documents.assert_called_once()

    def test_conflicting_committed_vector_aborts_without_overwrite(self) -> None:
        harness = VectorRetryHarness()
        harness.outcomes = [(DatabaseUnavailable(errors.ConnectionFailure(PRIVATE), 'commit'), 1)]
        harness.after_failure = lambda: harness.snapshot['chunks'][0].update(embedding=json.dumps([1.0] * 1024))
        harness.run()
        self.assertEqual(len(harness.writes), 1)
        self.assertNotIn('job_publish', harness.events)

    def test_stop_or_expired_budget_prevents_retry(self) -> None:
        harness = VectorRetryHarness()
        harness.outcomes = [(DatabaseUnavailable(errors.ConnectionFailure(PRIVATE)), 0)]
        harness.after_failure = harness.worker.stop.set
        harness.run()
        self.assertEqual(len(harness.writes), 1)
        self.assertNotIn('job_publish', harness.events)
        harness = VectorRetryHarness()
        with operation_budget(1) as budget:
            budget.deadline = 0
            with self.assertRaises(TimeoutError):
                harness.worker.persist_vectors(harness.job, harness.snapshot, [], threading.Event())
        self.assertEqual(harness.writes, [])

    def test_real_asset_checks_are_not_repeated_during_vector_retry(self) -> None:
        harness = ingestion_fixtures.IngestionHarness(ingestion_fixtures.paper(images=True))
        harness.snapshot = ingestion_fixtures.checkpoint(harness.doc)
        for row in harness.snapshot['elements']:
            if row['element_id'] not in harness.images: continue
            content = harness.images[row['element_id']]
            key = 'fixture/' + row['element_id'] + '.png'
            row.update(asset_bucket='research-assets', asset_key=key, asset_sha256=hashlib.sha256(content).hexdigest())
            harness.blobs['research-assets', key] = content
        failed = False
        def rpc(name: str, args: tuple = ()) -> dict | None:
            nonlocal failed
            if name == 'job_vectors' and not failed:
                failed = True
                raise DatabaseUnavailable(errors.LockNotAvailable(PRIVATE), 'rpc_execution')
            return harness.rpc(name, args)
        harness.worker.db.rpc.side_effect = rpc
        with patch('src.provider_policy.OperationBudget.sleep'): harness.run().assert_not_called()
        self.assertEqual(harness.state, 'ready')
        self.assertEqual(harness.worker.storage.get.call_count, len(harness.images))
        harness.worker.embeddings.embed_documents.assert_called_once()
        harness.worker.storage.put.assert_not_called()


if __name__ == '__main__':
    unittest.main()
