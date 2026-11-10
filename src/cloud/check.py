"""Secret-safe configuration checks; --live adds read-only service probes."""
from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Any

import httpx
from dotenv import dotenv_values

from src.cloud.database import (Database, DatabaseConfigurationError, DatabaseConnectionFailure,
                                DatabaseUnavailable, RuntimeConnection, connection_options)
from src.cloud.settings import ConfigurationError, PROJECT_ROOT, Settings
from src.cloud.storage import Storage


def local_checks(settings: Settings, frontend: Path = PROJECT_ROOT / 'frontend') -> dict[str, Any]:
    results: dict[str, Any] = {}
    for component, check in (('api', settings.require_api), ('worker', settings.require_worker)):
        try:
            check()
            results[component] = {'ok': True}
        except ConfigurationError as exc:
            results[component] = {'ok': False, 'detail': str(exc)}
    # Vite accepts .env and .env.local; the latter overrides the former.
    values = {**dotenv_values(frontend / '.env', encoding='utf-8-sig'),
              **dotenv_values(frontend / '.env.local', encoding='utf-8-sig')}
    names = ('VITE_SUPABASE_URL', 'VITE_SUPABASE_PUBLISHABLE_KEY', 'VITE_API_BASE_URL')
    configured = {name: bool(values.get(name)) for name in names}
    matches = (bool(settings.supabase_url and settings.publishable_key)
               and (values.get(names[0]) or '').rstrip('/') == settings.supabase_url
               and values.get(names[1]) == settings.publishable_key)
    results['frontend'] = {'ok': all(configured.values()) and matches,
                           'configured': configured, 'matches_backend_public_config': matches}
    return results


def live_checks(settings: Settings) -> dict[str, Any]:
    """Never upload, ingest, send email, create users, claim jobs or delete data."""
    results: dict[str, Any] = {}
    for name, url, role, worker in (('api_database', settings.database_url, 'researchlens_api', False),
                                    ('worker_database', settings.worker_database_url, 'researchlens_worker', True)):
        try:
            settings.require_database(worker)
        except ConfigurationError as exc:
            results[name] = {'ok': False, 'detail': str(exc)}
            continue
        database = Database(url, role, pool_size=1)
        try:
            with database.transaction() as conn:
                vector = conn.execute("select extversion from pg_extension where extname='vector'").fetchone()
                tables = conn.execute("select c.relname,c.relrowsecurity from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='researchlens' and c.relkind='r' order by c.relname").fetchall()
                dimension = conn.execute("select format_type(a.atttypid,a.atttypmod) as type from pg_attribute a join pg_class c on c.oid=a.attrelid join pg_namespace n on n.oid=c.relnamespace where n.nspname='researchlens' and c.relname='document_chunks' and a.attname='embedding'").fetchone()
                trigger = conn.execute("select t.tgenabled,p.prosecdef from pg_trigger t join pg_proc p on p.oid=t.tgfoid where t.tgname='researchlens_new_auth_user' and not t.tgisinternal").fetchone()
            results[name] = {'ok': bool(vector) and len(tables) == 7 and all(t['relrowsecurity'] for t in tables)
                             and dimension is not None and dimension['type'].split('.')[-1] == 'vector(1024)'
                             and bool(trigger and trigger['tgenabled'] != 'D' and trigger['prosecdef']),
                             'restricted_login_verified': True, 'rls_table_count': len(tables),
                             'all_application_tables_have_rls': all(t['relrowsecurity'] for t in tables),
                             'pgvector_1024_dimensions': dimension is not None and dimension['type'].split('.')[-1] == 'vector(1024)',
                             'auth_profile_trigger_enabled': bool(trigger and trigger['tgenabled'] != 'D' and trigger['prosecdef'])}
        except (DatabaseConfigurationError, DatabaseUnavailable) as exc:
            results[name] = {'ok': False, 'detail': str(exc)}
            if isinstance(exc, DatabaseUnavailable):
                # A pool acquisition timeout hides the original driver failure.
                # One bounded direct probe reports only the sanitized classification.
                try:
                    with RuntimeConnection.connect(url, **connection_options(url)):
                        results[name]['detail'] = 'The connection succeeded on retry; rerun the check.'
                except DatabaseConnectionFailure as failure:
                    results[name].update(detail=str(failure), connection_failure=failure.code)
                except Exception as failure:
                    results[name].update(detail='Database connection probe failed', error_type=type(failure).__name__)
        except Exception as exc:
            results[name] = {'ok': False, 'detail': 'Database inspection failed', 'error_type': type(exc).__name__}
        finally:
            database.close()
    try:
        with httpx.Client(timeout=10, follow_redirects=False) as client:
            response = client.get(settings.supabase_url + '/auth/v1/settings',
                                  headers={'apikey': settings.publishable_key})
            response.raise_for_status()
            auth = response.json()
        external = auth.get('external', {})
        results['auth'] = {'ok': bool(external.get('email') and external.get('google'))
                           and auth.get('mailer_autoconfirm') is False,
                           'email_provider_enabled': bool(external.get('email')),
                           'google_provider_enabled': bool(external.get('google')),
                           'email_confirmation_required': auth.get('mailer_autoconfirm') is False}
    except Exception as exc:
        results['auth'] = {'ok': False, 'detail': 'Auth settings probe failed', 'error_type': type(exc).__name__}
    try:
        if not settings.secret_key:
            raise ConfigurationError('SUPABASE_SECRET_KEY is required for the Auth account metadata probe')
        headers = {'apikey': settings.secret_key}
        if settings.secret_key.startswith('eyJ'):
            headers['Authorization'] = 'Bearer ' + settings.secret_key
        with httpx.Client(timeout=10, follow_redirects=False) as client:
            response = client.get(settings.supabase_url + '/auth/v1/admin/users',
                                  params={'per_page': 1000}, headers=headers)
            response.raise_for_status()
            users = response.json()['users']
        # Aggregate only: never output emails, UUIDs, metadata, access tokens or identities.
        results['auth_accounts'] = {'ok': True, 'observed_account_count': len(users),
                                   'email_confirmed_count': sum(bool(u.get('email_confirmed_at')) for u in users),
                                   'google_account_count': sum(
                                       any(i.get('provider') == 'google' for i in (u.get('identities') or []))
                                       or 'google' in ((u.get('app_metadata') or {}).get('providers') or [])
                                       or (u.get('app_metadata') or {}).get('provider') == 'google' for u in users)}
    except Exception as exc:
        results['auth_accounts'] = {'ok': False, 'detail': str(exc) if isinstance(exc, ConfigurationError) else 'Auth account metadata probe failed', 'error_type': type(exc).__name__}
    storage = Storage(settings)
    for bucket, size in (('research-pdfs', 50_000_000), ('research-assets', 10_000_000), ('profile-avatars', 2_000_000)):
        try:
            if not settings.secret_key:
                raise ConfigurationError('SUPABASE_SECRET_KEY is required for the Storage bucket probe')
            info = storage.request('GET', 'bucket/' + bucket).json()
            results[bucket] = {'ok': info.get('public') is False and info.get('file_size_limit') == size,
                               'private': info.get('public') is False, 'expected_size_limit': info.get('file_size_limit') == size}
        except Exception as exc:
            results[bucket] = {'ok': False, 'detail': str(exc) if isinstance(exc, ConfigurationError) else 'Storage bucket probe failed', 'error_type': type(exc).__name__}
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='Also perform read-only remote probes')
    options = parser.parse_args()
    # Third-party connection errors may contain connection details; report only the safe checks below.
    logging.disable(logging.CRITICAL)
    settings = Settings.from_env()
    checks = local_checks(settings)
    if options.live:
        checks.update(live_checks(settings))
    print(json.dumps(checks, indent=2))
    raise SystemExit(0 if all(result['ok'] for result in checks.values()) else 1)


if __name__ == '__main__':
    main()
