"""Small restricted pools with transaction-local verified identity."""
from __future__ import annotations

import json
import os
from fastapi import HTTPException
from psycopg.errors import RaiseException
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Self
from uuid import UUID

from psycopg import Connection, Error as PsycopgError, InterfaceError, OperationalError
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout


class DatabaseConfigurationError(RuntimeError):
    def __init__(self) -> None:
        super().__init__('Database must use the restricted runtime login. Check DATABASE_URL and WORKER_DATABASE_URL.')


class DatabaseUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__('Database service unavailable. Check the restricted connection credentials and network.')


SUPABASE_CA = Path(__file__).resolve().parent / 'certs' / 'supabase-prod-ca-2021.crt'

CONNECTION_FAILURE_DETAILS = {
    'missing_ca': 'Database CA certificate is missing. Set sslrootcert or PGSSLROOTCERT to a readable Supabase CA certificate.',
    'invalid_certificate': 'Database TLS certificate verification failed. Check the CA certificate and connection hostname.',
    'role_password_format': 'The pooler rejected the runtime role password format. Privately provision that role password in Supabase SQL Editor and update its matching connection URL.',
    'password_rejected': 'The database rejected the runtime credentials. Check the role password and URL encoding privately.',
    'pooler_tenant': 'The pooler could not find the runtime role or project. Check the pooler host and suffixed username.',
    'dns': 'The database hostname could not be resolved.',
    'refused': 'The database refused the connection. Check connectivity and project status.',
    'timeout': 'The database connection timed out.',
    'unavailable': 'The database connection failed. Check the restricted connection configuration and service status.',
}


def connection_failure_code(error: BaseException) -> str:
    """Classify driver errors in memory; never return their credential-bearing text."""
    message = str(error).lower()
    if 'root certificate file' in message and ('does not exist' in message or 'could not read' in message):
        return 'missing_ca'
    if any(marker in message for marker in ('certificate verify failed', 'self-signed certificate',
                                           'does not match host name', 'unable to get local issuer certificate')):
        return 'invalid_certificate'
    if 'unsupported or invalid secret format' in message:
        return 'role_password_format'
    if getattr(error, 'sqlstate', None) == '28P01' or any(marker in message for marker in (
            'password authentication failed', 'wrong password', 'invalid password', 'authentication failed')):
        return 'password_rejected'
    if 'tenant or user not found' in message:
        return 'pooler_tenant'
    if any(marker in message for marker in ('could not translate host name', 'name or service not known',
                                           'no such host is known', 'nodename nor servname')):
        return 'dns'
    if 'connection refused' in message:
        return 'refused'
    if any(marker in message for marker in ('timeout expired', 'connection timed out')):
        return 'timeout'
    return 'unavailable'


class DatabaseConnectionFailure(OperationalError):
    """A sanitized connection error, including for the pool's retry logger."""
    def __init__(self, code: str) -> None:
        self.code = code if code in CONNECTION_FAILURE_DETAILS else 'unavailable'
        super().__init__(CONNECTION_FAILURE_DETAILS[self.code])


class RuntimeConnection(Connection):
    @classmethod
    def connect(cls, conninfo: str = '', **kwargs: Any) -> Self:
        try:
            return super().connect(conninfo, **kwargs)
        except PsycopgError as exc:
            raise DatabaseConnectionFailure(connection_failure_code(exc)) from None


def connection_options(url: str) -> dict[str, Any]:
    """Supply public trust roots without overriding operator TLS configuration."""
    try:
        parts = conninfo_to_dict(url)
    except PsycopgError:
        raise DatabaseConfigurationError() from None
    options: dict[str, Any] = {'row_factory': dict_row, 'prepare_threshold': None}
    if 'connect_timeout' not in parts:
        options['connect_timeout'] = 10
    hosts = (parts.get('host') or '').split(',')
    hosted_supabase = all(host.endswith(('.supabase.co', '.pooler.supabase.com')) for host in hosts)
    mode = parts.get('sslmode') or os.getenv('PGSSLMODE', 'prefer')
    if hosted_supabase and mode in ('verify-ca', 'verify-full') and 'sslrootcert' not in parts and not os.getenv('PGSSLROOTCERT'):
        options['sslrootcert'] = str(SUPABASE_CA)
    return options


class Database:
    def __init__(self, url: str, role: str = 'researchlens_api', pool_size: int = 4) -> None:
        self.role = role
        self.pool = ConnectionPool(url, min_size=0, max_size=pool_size, timeout=10,
                                   connection_class=RuntimeConnection, kwargs=connection_options(url), open=False)

    @contextmanager
    def transaction(self, user_id: str | None = None) -> Iterator[Connection]:
        if user_id is not None:
            user_id = str(UUID(user_id))
        try:
            if self.pool.closed:
                self.pool.open()
            with self.pool.connection() as conn, conn.transaction():
                info = conn.execute("select current_user as name,session_user as login,rolsuper,rolbypassrls,rolcreaterole,rolcreatedb,exists(select 1 from pg_namespace where nspname in ('researchlens','researchlens_private') and nspowner=pg_roles.oid) as owns_schema,exists(select 1 from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='researchlens' and c.relowner=pg_roles.oid) as owns_tables from pg_roles where rolname=current_user").fetchone()
                if not info or info['name'] != self.role or info['rolsuper'] or info['rolbypassrls'] or info.get('login',self.role)!=self.role or any(info.get(k) for k in ('rolcreaterole','rolcreatedb','owns_schema','owns_tables')):
                    raise DatabaseConfigurationError()
                conn.execute("select set_config('request.jwt.claims',%s,true),set_config('statement_timeout','15000',true),set_config('lock_timeout','5000',true),set_config('idle_in_transaction_session_timeout','60000',true)",
                             (json.dumps({'sub': user_id, 'role': 'authenticated'} if user_id else {}),))
                yield conn
        except (OperationalError, InterfaceError, PoolTimeout):
            raise DatabaseUnavailable() from None

    def rpc(self, name: str, args: tuple[Any, ...] = (), user_id: str | None = None) -> Any:
        if not name.isidentifier():
            raise ValueError('Invalid internal function')
        try:
            with self.transaction(user_id) as conn:
                return self.call(conn, name, args)
        except RaiseException as exc:
            message=str(exc).splitlines()[0]
            if 'queue quota exceeded' in message.lower():
                raise HTTPException(429,'Ingestion queue capacity exceeded',headers={'Retry-After':'60'}) from None
            if 'quota exceeded' in message.lower() or 'size limit' in message.lower():
                raise HTTPException(413,'Application resource quota exceeded') from None
            if 'unavailable' in message.lower(): raise HTTPException(404,'Resource unavailable') from None
            if 'lifecycle transition' in message.lower(): raise HTTPException(409,'Operation conflicts with current document state') from None
            raise


    @staticmethod
    def call(conn: Connection, name: str, args: tuple[Any, ...] = ()) -> Any:
        from psycopg import sql
        query = sql.SQL('select researchlens_private.{}({}) as result').format(sql.Identifier(name), sql.SQL(',').join(sql.Placeholder() for _ in args))
        return conn.execute(query, args).fetchone()['result']

    def close(self) -> None:
        self.pool.close()
