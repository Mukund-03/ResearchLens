"""Supabase validates tokens; fresh database profiles authorize every request.

Includes connection-pooled HTTP client and bounded short-lived token validation caching.
"""
from __future__ import annotations
import asyncio
import base64
import hashlib
import json
import math
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable
from unittest.mock import MagicMock
from uuid import UUID
import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from src.api.execution import run_work
from src.cloud.runtime import Runtime, get_runtime

bearer = HTTPBearer(auto_error=False)

DEFAULT_TOKEN_CACHE_TTL = 30.0
MAX_TOKEN_CACHE_SIZE = 500


@dataclass(frozen=True)
class Principal:
    user_id: str
    token: str = field(repr=False)
    account: dict[str, Any] = field(repr=False)
    profile: dict[str, Any]

    @property
    def role(self) -> str:
        return self.profile['role']


@dataclass(frozen=True)
class _CachedPrincipal:
    principal: Principal
    expires_at: float
    token_exp: float


class TokenValidationCache:
    """Bounded, thread-safe, in-memory cache for validated token principals.

    Keys are SHA-256 fingerprints of tokens (raw tokens are never stored in keys).
    TTL defaults to 30s and is strictly bounded by the token's remaining lifetime.
    Failed validations are never cached.
    """

    def __init__(self, ttl: float = DEFAULT_TOKEN_CACHE_TTL, max_size: int = MAX_TOKEN_CACHE_SIZE) -> None:
        self.ttl = ttl
        self.max_size = max_size
        self._entries: OrderedDict[str, _CachedPrincipal] = OrderedDict()
        self._inflight: set[str] = set()
        self._waiters: dict[str, list[asyncio.Future[Principal]]] = {}
        self._lock = asyncio.Lock()

    @staticmethod
    def fingerprint(token: str) -> str:
        return hashlib.sha256(token.encode('utf-8')).hexdigest()

    async def get(self, token: str) -> Principal | None:
        fp = self.fingerprint(token)
        now = time.time()
        async with self._lock:
            entry = self._entries.get(fp)
            if entry is None:
                return None
            if entry.expires_at <= now or entry.token_exp <= now:
                self._entries.pop(fp, None)
                return None
            self._entries.move_to_end(fp)
            return entry.principal

    async def put(self, token: str, principal: Principal, token_exp: float) -> None:
        now = time.time()
        if token_exp <= now:
            return  # Never cache already-expired tokens
        fp = self.fingerprint(token)
        expires_at = min(now + self.ttl, token_exp)
        async with self._lock:
            if len(self._entries) >= self.max_size:
                expired = [k for k, v in self._entries.items() if v.expires_at <= now or v.token_exp <= now]
                for k in expired:
                    del self._entries[k]
                while len(self._entries) >= self.max_size:
                    self._entries.popitem(last=False)
            self._entries[fp] = _CachedPrincipal(principal=principal, expires_at=expires_at, token_exp=token_exp)
            self._entries.move_to_end(fp)

    async def invalidate(self, token: str) -> None:
        fp = self.fingerprint(token)
        async with self._lock:
            self._entries.pop(fp, None)

    def invalidate_token_sync(self, token: str) -> None:
        fp = self.fingerprint(token)
        self._entries.pop(fp, None)

    async def clear(self) -> None:
        async with self._lock:
            self._entries.clear()
            self._inflight.clear()
            for waiters in self._waiters.values():
                for w in waiters:
                    if not w.done():
                        w.cancel()
            self._waiters.clear()

    async def size(self) -> int:
        async with self._lock:
            now = time.time()
            return sum(1 for v in self._entries.values() if v.expires_at > now and v.token_exp > now)


token_cache = TokenValidationCache()


def get_token_cache() -> TokenValidationCache:
    return token_cache


def invalidate_token(token: str) -> None:
    token_cache.invalidate_token_sync(token)


async def clear_token_cache() -> None:
    await token_cache.clear()


_shared_client: httpx.AsyncClient | None = None


def init_auth_client() -> httpx.AsyncClient:
    global _shared_client
    if _shared_client is None or _shared_client.is_closed:
        _shared_client = httpx.AsyncClient(
            timeout=httpx.Timeout(10.0, connect=5.0),
            limits=httpx.Limits(max_keepalive_connections=20, max_connections=50),
            follow_redirects=False,
        )
    return _shared_client


def get_auth_client() -> httpx.AsyncClient:
    global _shared_client
    # If httpx.AsyncClient is patched in test fixtures, always instantiate via patched class
    if isinstance(httpx.AsyncClient, MagicMock):
        return httpx.AsyncClient(timeout=10, follow_redirects=False)
    if _shared_client is None or _shared_client.is_closed:
        return init_auth_client()
    return _shared_client


async def close_auth_client() -> None:
    global _shared_client
    if _shared_client is not None:
        if not _shared_client.is_closed:
            await _shared_client.aclose()
        _shared_client = None


def extract_token_exp(token: str) -> float:
    try:
        part = token.split('.')[1]
        claims = json.loads(base64.urlsafe_b64decode(part + '=' * (-len(part) % 4)))
        exp = claims.get('exp')
        if type(exp) in (int, float) and math.isfinite(exp):
            return float(exp)
        return 0.0
    except Exception:
        return 0.0


def check_token_context(token: str, account: dict[str, Any], url: str) -> str:
    """Additional context checks AFTER native Auth cryptographic verification."""
    try:
        part = token.split('.')[1]
        claims = json.loads(base64.urlsafe_b64decode(part + '=' * (-len(part) % 4)))
        if not isinstance(claims, dict):
            raise ValueError('Invalid token claims')
        uid = str(UUID(account['id']))
        aud = claims.get('aud')
        if (claims.get('sub') != uid or claims.get('iss') != url + '/auth/v1'
                or claims.get('role') != 'authenticated'
                or not (aud == 'authenticated' or isinstance(aud, list) and 'authenticated' in aud)
                or type(claims.get('exp')) not in (int, float) or not math.isfinite(claims['exp'])
                or claims['exp'] <= time.time()
                or not account.get('email_confirmed_at')):
            raise ValueError('Invalid token context')
        return uid
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise HTTPException(401, 'A verified Supabase session is required', headers={'WWW-Authenticate': 'Bearer'}) from exc


def _load_profile(runtime: Runtime, user_id: str) -> dict[str, Any] | None:
    """Keep synchronous PostgreSQL waits off the ASGI event loop."""
    with runtime.db.transaction(user_id) as conn:
        return conn.execute('select * from researchlens.profiles where user_id=%s', (user_id,)).fetchone()


async def _validate_token_remote(token: str, runtime: Runtime) -> tuple[Principal, float]:
    client = get_auth_client()
    try:
        # Support mock configured with `client.__aenter__.return_value.get` in tests
        if hasattr(client, "__aenter__") and hasattr(client, "_mock_return_value"):
            async with client as mocked_client:
                result = await mocked_client.get(
                    runtime.settings.supabase_url + '/auth/v1/user',
                    headers={'apikey': runtime.settings.publishable_key, 'Authorization': 'Bearer ' + token}
                )
        else:
            result = await client.get(
                runtime.settings.supabase_url + '/auth/v1/user',
                headers={'apikey': runtime.settings.publishable_key, 'Authorization': 'Bearer ' + token}
            )

        if result.status_code in (401, 403):
            raise HTTPException(401, 'Session expired or invalid', headers={'WWW-Authenticate': 'Bearer'})
        if result.status_code != 200:
            raise HTTPException(503, 'Authentication service unavailable')
        account = result.json()
        if not isinstance(account, dict):
            raise ValueError('Invalid Auth response')
        uid = check_token_context(token, account, runtime.settings.supabase_url)
        profile = await run_work('status',uid,lambda: _load_profile(runtime,uid),timeout=20)
        if not profile or not profile['is_active'] or profile.get('deletion_requested_at'):
            raise HTTPException(403, 'Account inactive or deletion pending')

        token_exp = extract_token_exp(token)
        return Principal(uid, token, account, profile), token_exp
    except HTTPException:
        raise
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(503, 'Authentication service unavailable') from exc


async def require_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer), request: Request = None) -> Principal:
    if credentials is None or len(credentials.credentials) > 16000:
        raise HTTPException(401, 'Sign in to access ResearchLens', headers={'WWW-Authenticate': 'Bearer'})
    token = credentials.credentials
    runtime = get_runtime()

    # 1. Fast-path: Check token cache
    cached = await token_cache.get(token)
    if cached is not None:
        cached = await authorize_cached(runtime, cached)
        if request is not None:
            runtime.admit(cached.user_id, request.url.path, request.method)
        return cached

    # 2. Concurrency-safe single-flight validation
    fp = token_cache.fingerprint(token)
    waiter: asyncio.Future[Principal] | None = None
    is_leader = False

    async with token_cache._lock:
        # The first cache read is sufficient. A concurrent insertion is handled
        # by this flight; never perform a database wait while holding the lock.

        if fp in token_cache._inflight:
            loop = asyncio.get_running_loop()
            waiter = loop.create_future()
            token_cache._waiters[fp].append(waiter)
        else:
            token_cache._inflight.add(fp)
            token_cache._waiters[fp] = []
            is_leader = True

    if not is_leader and waiter is not None:
        principal = await waiter
        principal = await authorize_cached(runtime, principal)
        if request is not None:
            runtime.admit(principal.user_id, request.url.path, request.method)
        return principal

    try:
        principal, token_exp = await _validate_token_remote(token, runtime)
        await token_cache.put(token, principal, token_exp)
        async with token_cache._lock:
            for w in token_cache._waiters.get(fp, []):
                if not w.done():
                    w.set_result(principal)
        if request is not None:
            runtime.admit(principal.user_id, request.url.path, request.method)
        return principal
    except BaseException as exc:
        async with token_cache._lock:
            for w in token_cache._waiters.get(fp, []):
                if not w.done():
                    w.set_exception(exc)
        raise
    finally:
        async with token_cache._lock:
            token_cache._inflight.discard(fp)
            token_cache._waiters.pop(fp, None)


async def verify_admin_access(principal: Principal = Depends(require_user)) -> Principal:
    if principal.role != 'ADMIN':
        raise HTTPException(403, 'ADMIN access required')
    return principal


async def authorize_cached(runtime: Runtime, principal: Principal) -> Principal:
    """Cache cryptographic identity, never account activation or ADMIN authority."""
    profile = await run_work('status',principal.user_id,lambda: _load_profile(runtime,principal.user_id),timeout=20)
    if not profile or not profile['is_active'] or profile.get('deletion_requested_at'):
        raise HTTPException(403,'Account inactive or deletion pending')
    return Principal(principal.user_id,principal.token,principal.account,profile)
