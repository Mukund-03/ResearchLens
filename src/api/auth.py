"""Supabase validates tokens; fresh database profiles authorize every request."""
from __future__ import annotations
import base64
import json
import math
import time
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID
import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.concurrency import run_in_threadpool
from src.cloud.runtime import Runtime, get_runtime

bearer = HTTPBearer(auto_error=False)

@dataclass(frozen=True)
class Principal:
    user_id: str
    token: str = field(repr=False)
    account: dict[str, Any] = field(repr=False)
    profile: dict[str, Any]

    @property
    def role(self) -> str:
        return self.profile['role']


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


async def require_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer), request: Request = None) -> Principal:
    if credentials is None or len(credentials.credentials) > 16000:
        raise HTTPException(401, 'Sign in to access ResearchLens', headers={'WWW-Authenticate': 'Bearer'})
    token = credentials.credentials
    runtime = get_runtime()
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
            result = await client.get(runtime.settings.supabase_url + '/auth/v1/user',
                headers={'apikey': runtime.settings.publishable_key, 'Authorization': 'Bearer ' + token})
        if result.status_code in (401, 403):
            raise HTTPException(401, 'Session expired or invalid', headers={'WWW-Authenticate': 'Bearer'})
        if result.status_code != 200:
            raise HTTPException(503, 'Authentication service unavailable')
        account = result.json()
        if not isinstance(account, dict):
            raise ValueError('Invalid Auth response')
        uid = check_token_context(token, account, runtime.settings.supabase_url)
        profile = await run_in_threadpool(_load_profile, runtime, uid)
        if not profile or not profile['is_active'] or profile.get('deletion_requested_at'):
            raise HTTPException(403, 'Account inactive or deletion pending')
        if request is not None: runtime.admit(uid,request.url.path)
        return Principal(uid, token, account, profile)
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(503, 'Authentication service unavailable') from exc


async def verify_admin_access(principal: Principal = Depends(require_user)) -> Principal:
    if principal.role != 'ADMIN':
        raise HTTPException(403, 'ADMIN access required')
    return principal
