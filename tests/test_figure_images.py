"""Private figure admission, Storage failures, revision checks and bounded caching."""
from __future__ import annotations
import hashlib
import asyncio
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
import httpx
from src.api.auth import Principal, require_user
from src.api.execution import Capacity
from src.api.main import create_app
from src.api.state import get_app_state
from src.cloud.figure_assets import FigureAssetCache
from src.cloud.repository import CloudState
from src.cloud.runtime import Runtime
from src.cloud.settings import Settings
from src.cloud.storage import Storage

USER = '11111111-1111-4111-8111-111111111111'
DOC = '22222222-2222-4222-8222-222222222222'
REV = '33333333-3333-4333-8333-333333333333'


class FigureTests(unittest.TestCase):
    def test_image_capacity_is_separate_and_total_limits_remain(self) -> None:
        slots = Capacity({'read': (6, 3), 'figure': (3, 3), 'retrieval': (2, 1)}, 8)
        reads = [slots.acquire('read', USER) for _ in range(3)]
        images = [slots.acquire('figure', USER) for _ in range(3)]
        with self.assertRaises(HTTPException) as cm: slots.acquire('figure', USER)
        self.assertEqual(cm.exception.status_code, 429)
        self.assertEqual(cm.exception.headers['Retry-After'], '5')
        with self.assertRaises(HTTPException) as cm: slots.acquire('read', USER)
        self.assertEqual(cm.exception.detail, 'Operation capacity exceeded. Retry shortly.')
        retrieval = slots.acquire('retrieval', USER)
        with self.assertRaises(HTTPException): slots.acquire('retrieval', USER)
        for release in reads + images + [retrieval]: release()
        self.assertEqual(slots.active, 0)

    def client(self, state: object, authorized: bool = True) -> TestClient:
        app = create_app()
        principal = Principal(USER, 'test-token', {}, {})
        if authorized: app.dependency_overrides[require_user] = lambda: principal
        app.dependency_overrides[get_app_state] = lambda: state
        return TestClient(app)

    def test_endpoint_requires_auth_and_valid_identifiers(self) -> None:
        state = SimpleNamespace(user=Principal(USER, 'token', {}, {}), read_asset=MagicMock(return_value=b'png'))
        client = self.client(state, False)
        self.assertEqual(client.get(f'/api/documents/{DOC}/figures/elem_1/image').status_code, 401)
        state.read_asset.assert_not_called()
        client = self.client(state)
        self.assertEqual(client.get(f'/api/documents/{DOC}/figures/elem.1/image').status_code, 400)
        self.assertEqual(client.get(f'/api/documents/{DOC}/figures/elem_1/image?revision_id=invalid').status_code, 400)
        r = client.get(f'/api/documents/{DOC}/figures/elem_1/image?revision_id={REV}')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers['cache-control'], 'private, no-store')
        self.assertIn('figure;dur=', r.headers['server-timing'])
        state.read_asset.assert_called_once_with(DOC, 'elem_1', REV)

    def test_endpoint_429_retry_header_and_cors_are_visible(self) -> None:
        from src.api.execution import capacity
        releases = [capacity.acquire('figure', USER) for _ in range(3)]
        try:
            state = SimpleNamespace(user=Principal(USER, 'token', {}, {}), read_asset=MagicMock())
            r = self.client(state).get(f'/api/documents/{DOC}/figures/elem_1/image', headers={'Origin':'http://localhost:5173'})
            self.assertEqual(r.status_code, 429)
            self.assertEqual(r.json()['code'], 'figure_capacity_exceeded')
            self.assertEqual(r.headers['retry-after'], '5')
            self.assertIn('Retry-After', r.headers['access-control-expose-headers'])
            state.read_asset.assert_not_called()
        finally:
            for release in releases: release()

    def test_three_figure_requests_keep_fresh_profile_checks_without_status_conflict(self) -> None:
        from src.api import auth
        principal = Principal(USER, 'fixture-token', {}, {'role':'USER','is_active':True})
        runtime = MagicMock()
        state = SimpleNamespace(user=principal,read_asset=lambda *_: b'image')
        app = create_app()
        app.dependency_overrides[get_app_state] = lambda: state

        def profile(*_: object) -> dict:
            time.sleep(0.05)
            return {'role':'USER','is_active':True}

        async def burst(path: str) -> list[int]:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://fixture') as client:
                results = await asyncio.gather(*(client.get(path,headers={'Authorization':'Bearer fixture-token'}) for _ in range(3)))
                return [r.status_code for r in results]

        with patch.object(auth,'get_runtime',return_value=runtime), patch.object(auth.token_cache,'get',new=AsyncMock(return_value=principal)), patch.object(auth,'_load_profile',side_effect=profile) as load:
            statuses = asyncio.run(burst(f'/api/documents/{DOC}/figures/elem_1/image'))
            self.assertEqual(statuses,[200,200,200])
            self.assertEqual(load.call_count,3)  # No profile check was cached or skipped.

        # Non-image status admission remains exactly two per user, four globally.
        from src.api.execution import status_capacity
        releases=[status_capacity.acquire('status',USER) for _ in range(2)]
        try:
            with self.assertRaises(HTTPException): status_capacity.acquire('status',USER)
            self.assertEqual(status_capacity.total,4)
        finally:
            for release in releases: release()

    def test_image_minute_quota_does_not_consume_retrieval_quota(self) -> None:
        runtime = object.__new__(Runtime)
        runtime._budgets = __import__('collections').defaultdict(__import__('collections').deque)
        runtime._budget_lock = threading.Lock()
        path = f'/api/documents/{DOC}/figures/elem_1/image'
        for _ in range(180): runtime.admit(USER, path, 'GET')
        with self.assertRaises(HTTPException) as cm: runtime.admit(USER, path, 'GET')
        self.assertEqual(cm.exception.detail['code'], 'figure_rate_limited')
        self.assertEqual(cm.exception.headers['Retry-After'], '60')
        for _ in range(12): runtime.admit(USER, f'/api/documents/{DOC}/search')
        with self.assertRaises(HTTPException) as cm: runtime.admit(USER, f'/api/documents/{DOC}/search')
        self.assertEqual(cm.exception.detail, 'Request budget exceeded. Retry shortly.')

    def state(self) -> tuple[CloudState, MagicMock, dict]:
        content = b'validated-image'
        row = {'revision_id': REV, 'asset_key': f'{USER}/{DOC}/{REV}/elem_1.png', 'asset_bucket': 'research-assets',
               'asset_sha256': hashlib.sha256(content).hexdigest(), 'asset_size_bytes': len(content), 'asset_mime_type': 'image/png'}
        runtime = MagicMock()
        runtime.settings.max_asset_bytes = 10_000_000
        runtime.figure_cache = FigureAssetCache()
        runtime.figure_storage.get.return_value = content
        conn = runtime.db.transaction.return_value.__enter__.return_value
        conn.execute.return_value.fetchone.return_value = row
        state = CloudState(runtime, Principal(USER, 'user-token', {}, {}))
        state.row = MagicMock(return_value={'id': DOC})
        return state, conn, row

    def test_owner_and_element_fail_before_cache_or_storage(self) -> None:
        state, conn, _ = self.state()
        state.row.return_value = None
        with self.assertRaises(HTTPException) as cm: state.read_asset(DOC, 'elem_1')
        self.assertEqual(cm.exception.status_code, 404)
        state.runtime.figure_storage.get.assert_not_called()
        state.row.return_value = {'id': DOC}
        conn.execute.return_value.fetchone.return_value = None
        with patch('src.cloud.repository.Database.call'):
            with self.assertRaises(HTTPException): state.read_asset(DOC, 'not-a-figure')
        state.runtime.figure_storage.get.assert_not_called()

    def test_cache_hits_still_lock_authorize_and_match_active_revision(self) -> None:
        state, conn, _ = self.state()
        with patch('src.cloud.repository.Database.call') as call:
            self.assertEqual(state.read_asset(DOC, 'elem_1', REV), b'validated-image')
            self.assertEqual(state.read_asset(DOC, 'elem_1', REV), b'validated-image')
            self.assertEqual(call.call_count, 2)
        state.runtime.figure_storage.get.assert_called_once_with('research-assets', f'{USER}/{DOC}/{REV}/elem_1.png', 'user-token')
        state.db.transaction.assert_called_with(USER)
        sql = conn.execute.call_args.args[0]
        self.assertIn("e.element_type='picture'", sql)
        self.assertIn("d.ingestion_status='ready'", sql)
        with patch('src.cloud.repository.Database.call'):
            with self.assertRaises(HTTPException) as cm: state.read_asset(DOC, 'elem_1', DOC)
        self.assertEqual(cm.exception.status_code, 409)

    def test_scope_and_hash_corruption_fail_closed(self) -> None:
        for field, value in [('asset_key', 'other/path'), ('asset_bucket', 'public'), ('asset_mime_type', 'text/html'), ('asset_sha256', 'wrong')]:
            state, _, row = self.state(); row[field] = value
            with patch('src.cloud.repository.Database.call'):
                with self.assertRaises(HTTPException): state.read_asset(DOC, 'elem_1')
            self.assertIsNone(state.runtime.figure_cache.get((USER, DOC, REV, 'elem_1', row['asset_sha256'])))

    def test_warm_cache_cannot_bypass_deletion_or_superseded_revision(self) -> None:
        state, _, row = self.state()
        with patch('src.cloud.repository.Database.call'):
            state.read_asset(DOC, 'elem_1', REV)
            state.row.return_value = None
            with self.assertRaises(HTTPException) as cm: state.read_asset(DOC, 'elem_1', REV)
            self.assertEqual(cm.exception.status_code, 404)
            state.row.return_value = {'id':DOC}
            row['revision_id'] = DOC
            row['asset_key'] = f'{USER}/{DOC}/{DOC}/elem_1.png'
            with self.assertRaises(HTTPException) as cm: state.read_asset(DOC, 'elem_1', REV)
            self.assertEqual(cm.exception.status_code, 409)
        state.runtime.figure_storage.get.assert_called_once()

    def test_cache_memory_expiry_and_tenant_scope(self) -> None:
        cache = FigureAssetCache(max_bytes=6, max_entries=2, ttl=0.02)
        a = (USER, DOC, REV, 'e1', 'hash'); b = ('other-user', DOC, REV, 'e1', 'hash')
        cache.put(a, b'1234'); self.assertEqual(cache.get(a), b'1234'); self.assertIsNone(cache.get(b))
        cache.put(b, b'1234'); self.assertIsNone(cache.get(a))
        time.sleep(0.025); self.assertIsNone(cache.get(b))

    def test_storage_client_reuses_connections_but_credentials_are_request_scoped(self) -> None:
        storage = Storage(Settings('https://fixture.invalid', 'publishable', '', '', 'secret'), reuse_connections=True)
        client = MagicMock()
        client.request.return_value = httpx.Response(200, content=b'image')
        with patch.object(storage, '_new_client', return_value=client) as factory:
            storage.get('research-assets', 'path', 'user-A'); storage.get('research-assets', 'path', 'user-B')
        factory.assert_called_once()
        self.assertEqual([c.kwargs['headers']['Authorization'] for c in client.request.call_args_list], ['Bearer user-A', 'Bearer user-B'])
        storage.close(); client.close.assert_called_once()

    def test_storage_error_status_and_retry_are_safe(self) -> None:
        for status in [401, 403, 404, 429, 500, 503]:
            storage = Storage(Settings('https://fixture.invalid', 'publishable', '', '', 'secret'), reuse_connections=True)
            client = MagicMock()
            client.request.return_value = httpx.Response(status, content=b'secret internal response', headers={'Retry-After':'7'})
            with patch.object(storage, '_new_client', return_value=client):
                with self.assertRaises(HTTPException) as cm: storage.get('research-assets', 'path', 'token')
            self.assertEqual(cm.exception.status_code, status if status in [401,403,404,429] else 503)
            self.assertNotIn('secret', str(cm.exception.detail))
            if status in [429,500,503]: self.assertEqual(cm.exception.headers['Retry-After'], '7')
            storage.close()


if __name__ == '__main__': unittest.main()
