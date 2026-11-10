"""Authentication checks use native Auth validation and fresh profiles."""
from __future__ import annotations
import base64
import json
import time
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from src.api.auth import Principal, check_token_context, require_user, verify_admin_access, TokenValidationCache, token_cache
from src.api.routers.account import google_picture, ProfileEdit
from src.api.main import create_app
from src.cloud.database import DatabaseUnavailable
from fastapi.testclient import TestClient

UID = '12345678-1234-1234-1234-123456789abc'
URL = 'https://odhvvdqecmqyapmlfqmk.supabase.co'

def token(**changes) -> str:
    claims = {'sub': UID, 'iss': URL+'/auth/v1', 'aud': 'authenticated', 'role': 'authenticated', 'exp': time.time()+60, **changes}
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=')
    return 'header.'+payload+'.signature'

class TestAuth(unittest.IsolatedAsyncioTestCase):
    async def test_guests_and_old_shared_keys_are_rejected(self) -> None:
        with self.assertRaises(HTTPException) as error:
            await require_user(None)
        self.assertEqual(error.exception.status_code, 401)
        runtime = MagicMock()
        runtime.settings.supabase_url = URL
        response = MagicMock(status_code=401)
        with patch('src.api.auth.get_runtime', return_value=runtime), patch('src.api.auth.httpx.AsyncClient') as factory:
            factory.return_value.__aenter__.return_value.get = AsyncMock(return_value=response)
            with self.assertRaises(HTTPException) as error:
                await require_user(HTTPAuthorizationCredentials(scheme='Bearer', credentials='dev-admin-secret-key-change-in-prod'))
        self.assertEqual(error.exception.status_code, 401)
        runtime.db.transaction.assert_not_called()

    async def test_validated_identity_uses_fresh_database_role(self) -> None:
        runtime = MagicMock()
        runtime.settings.supabase_url = URL
        conn = runtime.db.transaction.return_value.__enter__.return_value
        conn.execute.return_value.fetchone.return_value = {'role': 'USER', 'is_active': True}
        response = MagicMock(status_code=200)
        response.json.return_value = {'id': UID, 'email_confirmed_at': 'verified', 'user_metadata': {'role': 'ADMIN'}}
        with patch('src.api.auth.get_runtime', return_value=runtime), patch('src.api.auth.httpx.AsyncClient') as factory:
            factory.return_value.__aenter__.return_value.get = AsyncMock(return_value=response)
            user = await require_user(HTTPAuthorizationCredentials(scheme='Bearer', credentials=token()))
        self.assertEqual(user.role, 'USER')
        runtime.db.transaction.assert_called_once_with(UID)
        with self.assertRaises(HTTPException) as error:
            await verify_admin_access(user)
        self.assertEqual(error.exception.status_code, 403)

    async def test_inactive_profile_is_denied(self) -> None:
        runtime = MagicMock()
        runtime.settings.supabase_url = URL
        runtime.db.transaction.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = {'role':'ADMIN','is_active':False}
        response = MagicMock(status_code=200)
        response.json.return_value = {'id':UID,'email_confirmed_at':'yes'}
        with patch('src.api.auth.get_runtime', return_value=runtime), patch('src.api.auth.httpx.AsyncClient') as factory:
            factory.return_value.__aenter__.return_value.get = AsyncMock(return_value=response)
            with self.assertRaises(HTTPException) as error:
                await require_user(HTTPAuthorizationCredentials(scheme='Bearer', credentials=token()))
        self.assertEqual(error.exception.status_code,403)

    async def test_email_and_google_accounts_follow_the_same_verified_profile_boundary(self) -> None:
        for provider in ('email', 'google'):
            runtime = MagicMock()
            runtime.settings.supabase_url = URL
            runtime.settings.publishable_key = 'test-only-public-key'
            runtime.db.transaction.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = {'role': 'USER', 'is_active': True}
            response = MagicMock(status_code=200)
            response.json.return_value = {'id': UID, 'email_confirmed_at': 'verified', 'identities': [{'provider': provider}], 'user_metadata': {'role': 'ADMIN'}}
            with patch('src.api.auth.get_runtime', return_value=runtime), patch('src.api.auth.httpx.AsyncClient') as factory:
                native = factory.return_value.__aenter__.return_value.get = AsyncMock(return_value=response)
                principal = await require_user(HTTPAuthorizationCredentials(scheme='Bearer', credentials=token()))
            self.assertEqual(principal.role, 'USER')
            self.assertEqual(principal.user_id, UID)
            self.assertEqual(native.call_args.args[0], URL + '/auth/v1/user')
            self.assertEqual(native.call_args.kwargs['headers']['apikey'], 'test-only-public-key')
            runtime.db.transaction.assert_called_once_with(UID)

    async def test_auth_outage_and_malformed_response_do_not_reach_database(self) -> None:
        for response in (MagicMock(status_code=503), MagicMock(status_code=200)):
            response.json.return_value = ['malformed-response']
            runtime = MagicMock()
            runtime.settings.supabase_url = URL
            with patch('src.api.auth.get_runtime', return_value=runtime), patch('src.api.auth.httpx.AsyncClient') as factory:
                factory.return_value.__aenter__.return_value.get = AsyncMock(return_value=response)
                with self.assertRaises(HTTPException) as result:
                    await require_user(HTTPAuthorizationCredentials(scheme='Bearer', credentials=token()))
            self.assertEqual(result.exception.status_code, 503)
            runtime.db.transaction.assert_not_called()

    async def test_missing_profile_is_denied_without_creating_or_linking_accounts(self) -> None:
        runtime = MagicMock()
        runtime.settings.supabase_url = URL
        runtime.db.transaction.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = None
        response = MagicMock(status_code=200)
        response.json.return_value = {'id': UID, 'email_confirmed_at': 'verified', 'identities': [{'provider': 'google'}]}
        with patch('src.api.auth.get_runtime', return_value=runtime), patch('src.api.auth.httpx.AsyncClient') as factory:
            factory.return_value.__aenter__.return_value.get = AsyncMock(return_value=response)
            with self.assertRaises(HTTPException) as result:
                await require_user(HTTPAuthorizationCredentials(scheme='Bearer', credentials=token()))
        self.assertEqual(result.exception.status_code, 403)
        self.assertEqual(runtime.db.transaction.return_value.__enter__.return_value.execute.call_count, 1)

    def test_foreign_expired_unverified_or_mismatched_context(self) -> None:
        account = {'id':UID,'email_confirmed_at':'yes'}
        for changes in ({'iss':'https://another.supabase.co/auth/v1'}, {'exp':0}, {'exp':float('nan')}, {'exp':float('inf')}, {'aud':'service_role'}, {'sub':str('00000000-0000-0000-0000-000000000000')}, {'role':'service_role'}):
            with self.assertRaises(HTTPException):
                check_token_context(token(**changes), account, URL)
        with self.assertRaises(HTTPException):
            check_token_context(token(), {'id':UID}, URL)

    def test_nonobject_token_claims_are_unauthorized(self) -> None:
        payload = base64.urlsafe_b64encode(b'[]').decode().rstrip('=')
        with self.assertRaises(HTTPException) as result:
            check_token_context('header.' + payload + '.signature', {'id': UID}, URL)
        self.assertEqual(result.exception.status_code, 401)

    def test_profile_cannot_set_role_email_or_active(self) -> None:
        for field in ['role','email','is_active','user_id']:
            with self.assertRaises(ValueError):
                ProfileEdit(**{field:'ADMIN'})

    def test_google_picture_uses_provider_identity_and_safe_host(self) -> None:
        self.assertIsNone(google_picture({'user_metadata':{'avatar_url':'https://evil.test'}}))
        self.assertIsNone(google_picture({'identities':[{'provider':'google','identity_data':{'picture':'https://googleusercontent.com.evil.test/p'}}]}))
        self.assertEqual(google_picture({'identities':[{'provider':'google','identity_data':{'picture':'https://lh3.googleusercontent.com/p'}}]}), 'https://lh3.googleusercontent.com/p')

    def test_nullable_or_malformed_google_identity_does_not_break_account_loading(self) -> None:
        for account in ({'identities': None}, {'identities': [None]},
                        {'identities': [{'provider': 'google', 'identity_data': None}]},
                        {'identities': [{'provider': 'google', 'identity_data': {'picture': 'https://[invalid'}}]},
                        {'identities': [{'provider': 'google', 'identity_data': {'picture': 'https://user:secret@lh3.googleusercontent.com/p'}}]}):
            self.assertIsNone(google_picture(account))

    async def test_token_cache_reuses_principal_within_ttl(self) -> None:
        await token_cache.clear()
        runtime = MagicMock()
        runtime.settings.supabase_url = URL
        conn = runtime.db.transaction.return_value.__enter__.return_value
        conn.execute.return_value.fetchone.return_value = {'role': 'USER', 'is_active': True}
        response = MagicMock(status_code=200)
        response.json.return_value = {'id': UID, 'email_confirmed_at': 'verified'}

        user_token = token()
        with patch('src.api.auth.get_runtime', return_value=runtime), patch('src.api.auth.httpx.AsyncClient') as factory:
            factory.return_value.__aenter__.return_value.get = AsyncMock(return_value=response)
            # First request validates remotely and populates cache
            u1 = await require_user(HTTPAuthorizationCredentials(scheme='Bearer', credentials=user_token))
            self.assertEqual(u1.user_id, UID)
            self.assertEqual(factory.return_value.__aenter__.return_value.get.call_count, 1)

            # Second request reuses cached entry without calling Supabase again
            u2 = await require_user(HTTPAuthorizationCredentials(scheme='Bearer', credentials=user_token))
            self.assertEqual(u2.user_id, UID)
            self.assertEqual(factory.return_value.__aenter__.return_value.get.call_count, 1)

    async def test_token_cache_expires_with_jwt_exp(self) -> None:
        cache = TokenValidationCache(ttl=30.0)
        short_exp = time.time() + 2
        short_token = token(exp=short_exp)
        p = Principal(user_id=UID, token=short_token, account={'id': UID}, profile={'role': 'USER', 'is_active': True})
        await cache.put(short_token, p, token_exp=short_exp)

        # Before expiration
        self.assertIsNotNone(await cache.get(short_token))

        # After simulated token expiry
        with patch('src.api.auth.time.time', return_value=time.time() + 5):
            self.assertIsNone(await cache.get(short_token))

    async def test_invalid_token_is_never_cached(self) -> None:
        await token_cache.clear()
        cache = TokenValidationCache()
        bad_token = 'invalid.bad.token'
        self.assertIsNone(await cache.get(bad_token))

        runtime = MagicMock()
        runtime.settings.supabase_url = URL
        response = MagicMock(status_code=401)
        with patch('src.api.auth.get_runtime', return_value=runtime), patch('src.api.auth.httpx.AsyncClient') as factory:
            factory.return_value.__aenter__.return_value.get = AsyncMock(return_value=response)
            with self.assertRaises(HTTPException):
                await require_user(HTTPAuthorizationCredentials(scheme='Bearer', credentials=token()))
            # Cache must remain empty
            self.assertEqual(len(token_cache._entries), 0)

    async def test_token_cache_isolation_and_capacity_bound(self) -> None:
        cache = TokenValidationCache(ttl=60.0, max_size=3)
        tokens = [token(sub=f'user-{i}', exp=time.time() + 100) for i in range(5)]
        for i, t in enumerate(tokens):
            p = Principal(user_id=f'user-{i}', token=t, account={'id': f'user-{i}'}, profile={'role': 'USER', 'is_active': True})
            await cache.put(t, p, token_exp=time.time() + 100)

        # Cache size must not exceed max_size (3)
        self.assertEqual(len(cache._entries), 3)
        # Oldest tokens should have been evicted
        self.assertIsNone(await cache.get(tokens[0]))
        self.assertIsNone(await cache.get(tokens[1]))
        self.assertIsNotNone(await cache.get(tokens[4]))


class TestAuthHTTPFailures(unittest.TestCase):
    def test_me_reports_database_outage_as_503_after_successful_native_auth(self) -> None:
        runtime = MagicMock()
        runtime.settings.supabase_url = URL
        runtime.db.transaction.side_effect = DatabaseUnavailable()
        response = MagicMock(status_code=200)
        response.json.return_value = {'id': UID, 'email_confirmed_at': 'verified'}
        with patch('src.api.auth.get_runtime', return_value=runtime), patch('src.api.auth.httpx.AsyncClient') as factory:
            factory.return_value.__aenter__.return_value.get = AsyncMock(return_value=response)
            result = TestClient(create_app()).get('/api/me', headers={'Authorization': 'Bearer ' + token()})
        self.assertEqual(result.status_code, 503)
        self.assertIn('database service unavailable', result.json()['detail'])

    def test_readiness_checks_database_but_liveness_does_not(self) -> None:
        runtime = MagicMock()
        runtime.db.transaction.side_effect = DatabaseUnavailable()
        with patch('src.api.main.get_runtime', return_value=runtime):
            client = TestClient(create_app())
            self.assertEqual(client.get('/api/health').status_code, 200)
            self.assertEqual(client.get('/api/ready').status_code, 503)

    def test_unexpected_errors_do_not_log_secrets_or_exception_messages(self) -> None:
        runtime = MagicMock()
        runtime.db.transaction.side_effect = RuntimeError('do-not-expose credential or user text')
        with patch('src.api.main.get_runtime', return_value=runtime), self.assertLogs('researchlens.api', level='ERROR') as logs:
            result = TestClient(create_app(), raise_server_exceptions=False).get('/api/ready')
        self.assertEqual(result.status_code, 500)
        self.assertNotIn('do-not-expose', result.text + '\n'.join(logs.output))
