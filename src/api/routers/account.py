"""Native Auth owns credentials/email; this API manages application profiles only."""
from __future__ import annotations
from urllib.parse import urlparse
from uuid import uuid4
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from src.api.auth import Principal, require_user, invalidate_token
from src.cloud.database import Database
from src.cloud.runtime import Runtime, get_runtime
from src.cloud.storage import Storage, normalize_avatar
from src.api.execution import run_work

router = APIRouter(prefix='/me', tags=['Account'])

class ProfileEdit(BaseModel):
    model_config = ConfigDict(extra='forbid')
    display_name: str | None = Field(None, max_length=120)


def google_picture(account: dict) -> str | None:
    for identity in account.get('identities') or []:
        if not isinstance(identity, dict) or identity.get('provider') != 'google':
            continue
        data = identity.get('identity_data') or {}
        if not isinstance(data, dict):
            continue
        value = data.get('avatar_url') or data.get('picture')
        if isinstance(value, str):
            try:
                parsed = urlparse(value)
            except ValueError:
                continue
            host = parsed.hostname or ''
            if parsed.scheme == 'https' and not parsed.username and not parsed.password and (host == 'googleusercontent.com' or host.endswith('.googleusercontent.com')):
                return value
    return None


@router.get('')
def me(user: Principal = Depends(require_user)) -> dict:
    return {'user_id': user.user_id, 'email': user.account.get('email'), 'email_verified': bool(user.account.get('email_confirmed_at')),
            'profile': user.profile, 'avatar_url': '/api/me/avatar' if user.profile.get('avatar_path') else google_picture(user.account)}


@router.patch('')
def edit_profile(data: ProfileEdit, user: Principal = Depends(require_user), runtime: Runtime = Depends(get_runtime)) -> dict:
    with runtime.db.transaction(user.user_id) as conn:
        current = Database.call(conn, 'lock_profile')
        res = Database.call(conn, 'edit_profile', (data.display_name.strip() if data.display_name else None, current['avatar_path']))
    invalidate_token(user.token)
    return res


@router.put('/avatar')
async def upload_avatar(file: UploadFile = File(...), user: Principal = Depends(require_user), runtime: Runtime = Depends(get_runtime)) -> dict:
    content = await file.read(2_000_001)
    if len(content) > 2_000_000:
        raise HTTPException(413, 'Profile picture must be at most 2 MB')
    await file.close()
    def save(content: bytes = content) -> dict:
        content = normalize_avatar(content)
        path = f'{user.user_id}/{uuid4()}.png'
        storage = Storage(runtime.settings)
        with runtime.db.transaction(user.user_id) as conn:
            current = Database.call(conn, 'lock_profile')
            storage.put('profile-avatars', path, content, 'image/png')
            try:
                profile = Database.call(conn, 'edit_profile', (current['display_name'], path))
            except Exception:
                storage.remove('profile-avatars', [path])
                raise
        if current['avatar_path']:
            storage.remove('profile-avatars', [current['avatar_path']])
        return profile
    profile = await run_work('profile',user.user_id,save)
    invalidate_token(user.token)
    return profile



@router.delete('/avatar')
def remove_avatar(user: Principal = Depends(require_user), runtime: Runtime = Depends(get_runtime)) -> dict:
    with runtime.db.transaction(user.user_id) as conn:
        current = Database.call(conn, 'lock_profile')
        profile = Database.call(conn, 'edit_profile', (current['display_name'], None))
        if current['avatar_path']:
            Storage(runtime.settings).remove('profile-avatars', [current['avatar_path']])
    invalidate_token(user.token)
    return profile


@router.get('/avatar')
def avatar(user: Principal = Depends(require_user), runtime: Runtime = Depends(get_runtime)) -> Response:
    with runtime.db.transaction(user.user_id) as conn:
        current = Database.call(conn, 'lock_profile')
        if not current['avatar_path']:
            raise HTTPException(404, 'No custom picture')
        content = Storage(runtime.settings).get('profile-avatars', current['avatar_path'], user.token)
    return Response(content, media_type='image/png', headers={'Cache-Control': 'private, no-store'})


@router.delete('', status_code=202)
def delete_account(user: Principal = Depends(require_user), runtime: Runtime = Depends(get_runtime)) -> dict:
    runtime.db.rpc('delete_account', user_id=user.user_id)
    return {'status': 'deleting', 'message': 'Access revoked; worker will remove files, application data and Auth identity.'}
