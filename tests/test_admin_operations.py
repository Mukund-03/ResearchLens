"""Offline admin authorization and truthful/safe health observations."""
from __future__ import annotations
import logging
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient
from src.api.main import app as application, create_app
from src.api.auth import Principal, require_user
from src.api.state import get_app_state
from src.api.operations import OperationsMonitor
from src.cloud.database import DatabaseUnavailable
from src.provider_policy import operation_budget, ProviderTimeout
from src.observability import safe_event, recent_operational_events, _recent_events


class AdminAuthorizationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app()
        self.state = MagicMock()
        self.app.dependency_overrides[get_app_state] = lambda: self.state
        self.client = TestClient(self.app)

    def role(self, role: str) -> None:
        self.app.dependency_overrides[require_user] = lambda: Principal(
            '12345678-1234-1234-1234-123456789abc', 'fixture', {}, {'role':role,'is_active':True})

    def test_operations_registered_in_factory_and_uvicorn_application(self) -> None:
        for app in (self.app, application):
            with self.subTest(application='factory' if app is self.app else 'uvicorn'):
                paths = app.openapi()['paths']
                self.assertIn('get', paths['/api/admin/operations'])
                self.assertIn('post', paths['/api/admin/operations/check'])
                self.assertNotIn('/api/api/admin/operations', paths)

    def test_uvicorn_application_routes_reachable_before_authorization(self) -> None:
        # No token/probes: a registered protected route must return 401, not 404.
        client = TestClient(application)
        self.assertEqual(client.get('/api/admin/operations').status_code, 401)
        self.assertEqual(client.post('/api/admin/operations/check').status_code, 401)

    def test_guest_and_legacy_secret_cannot_access_admin(self) -> None:
        for headers in ({}, {'X-Admin-Key':'fixture'}):
            for method, path in [('GET','/api/admin/operations'), ('POST','/api/admin/operations/check'), ('GET','/api/system/status')]:
                self.assertEqual(self.client.request(method, path, headers=headers).status_code, 401)

    def test_user_direct_calls_denied_before_probes(self) -> None:
        self.role('USER')
        with patch('src.api.routers.operations.monitor') as factory:
            for method, path in [('GET','/api/admin/operations'), ('POST','/api/admin/operations/check'), ('GET','/api/system/status')]:
                self.assertEqual(self.client.request(method, path).status_code, 403)
            factory.assert_not_called()
        for path in ('overview','cache','models','history'):
            self.assertEqual(self.client.get('/api/admin/usage/'+path).status_code,403)

    def test_existing_usage_routes_return_real_store_metrics_to_admin(self) -> None:
        self.role('ADMIN')
        data = dict(total_requests=3,successful_requests=2,failed_requests=1,total_prompt_tokens=200,
                    total_completion_tokens=40,total_tokens=240,total_cached_tokens=20,total_uncached_tokens=180,
                    cache_hit_rate=10,requests_with_cache_hits=1,request_cache_hit_rate=50,estimated_cost_usd=None)
        self.state.usage_store.get_overview.return_value = data
        self.state.usage_store.get_cache_stats.return_value = data
        self.state.usage_store.get_model_stats.return_value = []
        self.state.usage_store.get_history.return_value = ([],0)
        overview = self.client.get('/api/admin/usage/overview')
        self.assertEqual(overview.status_code,200)
        self.assertEqual(overview.json()['total_tokens'],240)
        self.assertEqual(self.client.get('/api/admin/usage/cache').json()['total_cached_tokens'],20)
        self.assertEqual(self.client.get('/api/admin/usage/models').status_code,200)
        self.assertEqual(self.client.get('/api/admin/usage/history').status_code,200)

    def test_admin_probes_and_demotion(self) -> None:
        self.role('ADMIN')
        with patch('src.api.routers.operations.monitor') as factory:
            factory.return_value.snapshot.return_value = {'services':[], 'queue':None, 'events':[]}
            self.assertEqual(self.client.get('/api/admin/operations').status_code, 200)
            self.assertEqual(self.client.post('/api/admin/operations/check').status_code, 200)
            factory.return_value.check_external.assert_called_once_with(self.state)
            self.role('USER')
            self.assertEqual(self.client.get('/api/admin/operations').status_code, 403)


class HealthObservationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.monitor = OperationsMonitor()
        self.state = MagicMock()
        self.state.db.transaction.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = {'ok':1}
        self.state.db.rpc.return_value = {'active_leases':0,'expired_leases':0, 'counts':{},'recent_jobs':[]}

    def test_configuration_does_not_imply_external_or_idle_worker_health(self) -> None:
        snapshot = self.monitor.snapshot(self.state, 'fixture')
        services = {item['name']:item for item in snapshot['services']}
        self.assertEqual(services['database']['status'], 'healthy')
        for name in ('storage','jina','groq','worker'):
            self.assertEqual(services[name]['status'], 'unknown')

    def test_failure_keeps_last_success_and_safe_category_without_message(self) -> None:
        self.monitor.observe('database', lambda: None, 'Success')
        success = self.monitor.service('database')['last_success_at']
        def fail() -> None: raise RuntimeError('SQL parameters secret document vectors')
        self.monitor.observe('database', fail, 'Success')
        result = self.monitor.service('database')
        self.assertEqual(result['status'],'unavailable')
        self.assertEqual(result['last_success_at'],success)
        self.assertEqual(result['last_failure_category'],'dependency_unavailable')
        self.assertNotIn('SQL parameters',str(result))

    def test_database_failure_and_missing_aggregate_are_truthful(self) -> None:
        self.state.db.transaction.side_effect = DatabaseUnavailable()
        data = self.monitor.snapshot(self.state, 'fixture')
        self.assertIsNone(data['queue'])
        self.assertEqual(data['services'][1]['status'],'unavailable')
        self.state.db.transaction.side_effect = None
        self.state.db.rpc.side_effect = DatabaseUnavailable()
        self.assertIsNone(self.monitor.snapshot(self.state, 'fixture')['queue'])

    def test_expired_worker_leases_and_active_leases_distinguished(self) -> None:
        for active, expired, status in [(1,0,'healthy'),(1,1,'degraded'),(0,1,'unavailable')]:
            self.state.db.rpc.return_value.update(active_leases=active,expired_leases=expired)
            worker = next(s for s in self.monitor.snapshot(self.state,'fixture')['services'] if s['name']=='worker')
            self.assertEqual(worker['status'],status)

    def test_observations_expire_after_five_minutes(self) -> None:
        self.monitor.observe('jina', lambda:None, 'Success')
        self.monitor.observations['jina']['_observed_at'] -= 301
        data = self.monitor.service('jina')
        self.assertEqual(data['status'],'unknown')
        self.assertIsNotNone(data['last_success_at'])
        self.assertNotIn('_observed_at',data)

    def test_external_checks_first_request_and_throttle_no_raw_results(self) -> None:
        with patch('src.api.operations.Storage') as storage:
            storage.return_value.request.side_effect = lambda _,path: MagicMock(json=lambda:{'id':path.split('/')[1],'public':False})
            service = self.state.get_generation_service.return_value
            service.model = 'fixture-model'
            service._get_client.return_value.models.list.return_value.data = [MagicMock(id='fixture-model')]
            with patch('src.api.operations.time.monotonic',return_value=1):
                self.monitor.check_external(self.state)
                with self.assertRaises(Exception) as error: self.monitor.check_external(self.state)
                self.assertEqual(error.exception.status_code,429)
                for name in ('storage','jina','groq'): self.assertEqual(self.monitor.service(name)['status'],'healthy')
            self.state.get_embedding_service.return_value.embed_query.assert_called_once()
            self.assertIn('generation was not tested',self.monitor.observations['groq']['detail'])

    def test_cancelled_total_budget_skips_unexecuted_providers(self) -> None:
        cancelled = threading.Event()
        def storage(*args: object) -> object:
            cancelled.set()
            raise ProviderTimeout('deadline_exceeded')
        with patch('src.api.operations.Storage',side_effect=storage), operation_budget(120,cancelled):
            self.monitor.check_external(self.state)
        self.assertEqual(self.monitor.service('jina')['status'],'unknown')
        self.assertEqual(self.monitor.service('groq')['status'],'unknown')
        self.state.get_embedding_service.assert_not_called()

    def test_aggregate_sql_restricts_execution_without_widening_rls(self) -> None:
        sql = Path('supabase/migrations/20261117090000_researchlens_admin_operations.sql').read_text().lower()
        self.assertIn('if not researchlens_private.is_admin()',sql)
        self.assertIn("set search_path=''",sql)
        self.assertIn('from public,anon,authenticated,researchlens_worker',sql)
        self.assertNotIn('create policy',sql)
        for content in ('original_filename','embedding','owner_id'): self.assertNotIn(content,sql)

    def test_recent_events_bounded_private_and_optional(self) -> None:
        previous = list(_recent_events)
        try:
            logger = MagicMock(spec=logging.Logger)
            for index in range(105): safe_event(logger,'fixture_failed',logging.WARNING,code='database_timeout',user_id='private-user',error_message='private-text',count=index)
            events = recent_operational_events()
            self.assertEqual(len(events),100)
            self.assertEqual(events[0]['count'],'104')
            self.assertNotIn('private',str(events))
            with patch('src.observability._recent_events') as broken:
                broken.append.side_effect = RuntimeError('optional failure')
                safe_event(logger,'fixture_failed',logging.WARNING,code='failed')
        finally:
            _recent_events.clear(); _recent_events.extend(previous)
