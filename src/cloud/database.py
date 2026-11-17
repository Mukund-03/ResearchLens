"""Small restricted pools with transaction-local verified identity."""
from __future__ import annotations

import json
import os
import re
import time
import logging
from fastapi import HTTPException
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Self
from uuid import UUID

from psycopg import Connection, Error as PsycopgError, InterfaceError, OperationalError
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout


class DatabaseConfigurationError(RuntimeError):
    code = 'database_configuration_failed'

    def __init__(self) -> None:
        super().__init__('Database must use the restricted runtime login. Check DATABASE_URL and WORKER_DATABASE_URL.')


class DatabaseFailure(PsycopgError):
    """Sanitized driver failure; only controlled metadata crosses this boundary."""

    def __init__(self, error: BaseException | None = None,
                 phase: str = 'connection_acquisition', elapsed: float = 0.0) -> None:
        self.original_error_type = safe_error_type(error) if error is not None else 'unknown'
        self.original_sqlstate = safe_sqlstate(error)
        self.category, self.retryable = database_failure_category(error)
        self.code = 'database_' + self.category
        self.phase = phase
        self.elapsed = max(0.0, elapsed)
        super().__init__('Database operation failed (' + self.code + ').')

    def metadata(self) -> dict[str, Any]:
        return {'db_error_type': self.original_error_type, 'db_sqlstate': self.original_sqlstate or 'unknown',
                'db_category': self.category, 'db_phase': self.phase, 'db_duration': round(self.elapsed, 6)}


class DatabaseUnavailable(DatabaseFailure, RuntimeError):
    """Retains the existing API's unavailable-service exception boundary."""


def safe_error_type(error: BaseException) -> str:
    return re.sub(r'[^A-Za-z0-9_]', '_', type(error).__name__)[:80]


def safe_sqlstate(error: BaseException | None) -> str | None:
    state = getattr(error, 'original_sqlstate', None) or getattr(error, 'sqlstate', None)
    return state if isinstance(state, str) and re.fullmatch(r'[0-9A-Z]{5}', state) else None


def database_failure_category(error: BaseException | None) -> tuple[str, bool]:
    """Allowlist retryable conditions, without retaining provider/SQL diagnostics."""
    state = safe_sqlstate(error)
    transient = {'57014': 'statement_cancelled', '55P03': 'lock_unavailable',
                 '40P01': 'deadlock', '40001': 'serialization_failure',
                 '08000': 'connection_failed', '08001': 'connection_failed',
                 '08003': 'connection_failed', '08006': 'connection_failed',
                 '08007': 'connection_failed', '57P01': 'connection_failed',
                 '57P02': 'connection_failed', '57P03': 'connection_failed'}
    if state in transient:
        return transient[state], True
    if isinstance(error, DatabaseConnectionFailure):
        category = error.code
        return 'connection_' + category, category in ('dns', 'refused', 'timeout', 'unavailable')
    if isinstance(error, PoolTimeout):
        return 'pool_timeout', True
    if state == 'P0001':
        # The same controlled mappings as rpc() previously used; never retain text.
        message = str(error).partition('\n')[0].lower()
        if 'queue quota exceeded' in message: return 'queue_quota', False
        if 'quota exceeded' in message or 'size limit' in message: return 'resource_quota', False
        if 'unavailable' in message: return 'resource_unavailable', False
        if 'lifecycle transition' in message: return 'lifecycle_conflict', False
        return 'validation_failed', False
    if state and state.startswith('28'):
        return 'authentication_failed', False
    if state and state.startswith(('22', '23')):
        return 'data_invalid', False
    if state is None and isinstance(error, (OperationalError, InterfaceError)):
        return 'connection_failed', True
    return 'error', False


def database_error_metadata(error: BaseException) -> dict[str, Any]:
    failure = error if isinstance(error, DatabaseFailure) else getattr(error, 'database_failure', None)
    return failure.metadata() if isinstance(failure, DatabaseFailure) else {}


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
    def __init__(self, code: str, error: BaseException | None = None) -> None:
        self.code = code if code in CONNECTION_FAILURE_DETAILS else 'unavailable'
        self.original_error_type = safe_error_type(error) if error is not None else 'unknown'
        self.original_sqlstate = safe_sqlstate(error)
        super().__init__(CONNECTION_FAILURE_DETAILS[self.code])


class RuntimeConnection(Connection):
    @classmethod
    def connect(cls, conninfo: str = '', **kwargs: Any) -> Self:
        try:
            return super().connect(conninfo, **kwargs)
        except PsycopgError as exc:
            raise DatabaseConnectionFailure(connection_failure_code(exc), exc) from None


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
        started = time.monotonic()
        phase = 'connection_acquisition'
        execution_error: BaseException | None = None
        try:
            if self.pool.closed:
                self.pool.open()
            with self.pool.connection() as conn:
                phase = 'transaction_setup'
                with conn.transaction():
                    info = conn.execute("select current_user as name,session_user as login,rolsuper,rolbypassrls,rolcreaterole,rolcreatedb,exists(select 1 from pg_namespace where nspname in ('researchlens','researchlens_private') and nspowner=pg_roles.oid) as owns_schema,exists(select 1 from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='researchlens' and c.relowner=pg_roles.oid) as owns_tables from pg_roles where rolname=current_user").fetchone()
                    if not info or info['name'] != self.role or info['rolsuper'] or info['rolbypassrls'] or info.get('login',self.role)!=self.role or any(info.get(k) for k in ('rolcreaterole','rolcreatedb','owns_schema','owns_tables')):
                        raise DatabaseConfigurationError()
                    conn.execute("select set_config('request.jwt.claims',%s,true),set_config('statement_timeout','15000',true),set_config('lock_timeout','5000',true),set_config('idle_in_transaction_session_timeout','60000',true)",
                                 (json.dumps({'sub': user_id, 'role': 'authenticated'} if user_id else {}),))
                    phase = 'rpc_execution'
                    try:
                        yield conn
                    except BaseException as error:
                        execution_error = error
                        raise
                    phase = 'commit'
        except DatabaseFailure:
            raise
        except (PsycopgError, PoolTimeout) as error:
            # A failed rollback must not turn a permanent RPC/validation failure
            # into a retryable connection error.
            if execution_error is not None:
                if isinstance(execution_error, DatabaseFailure): raise execution_error from None
                if not isinstance(execution_error, PsycopgError): raise execution_error from None
                error = execution_error
            failure_type = DatabaseUnavailable if isinstance(error, (OperationalError, InterfaceError, PoolTimeout)) else DatabaseFailure
            failure = failure_type(error, phase, time.monotonic() - started)
            if isinstance(error, DatabaseConnectionFailure):
                failure.original_error_type = error.original_error_type
            from src.observability import safe_event
            safe_event(logging.getLogger(__name__), 'database_failed', level=logging.ERROR,
                       code=failure.code, **failure.metadata())
            raise failure from None

    def rpc(self, name: str, args: tuple[Any, ...] = (), user_id: str | None = None) -> Any:
        if not name.isidentifier():
            raise ValueError('Invalid internal function')
        try:
            with self.transaction(user_id) as conn:
                return self.call(conn, name, args)
        except DatabaseFailure as exc:
            exc.database_operation = 'database.' + name
            mappings = {'queue_quota': (429, 'Ingestion queue capacity exceeded'),
                        'resource_quota': (413, 'Application resource quota exceeded'),
                        'resource_unavailable': (404, 'Resource unavailable'),
                        'lifecycle_conflict': (409, 'Operation conflicts with current document state')}
            if exc.category not in mappings:
                raise
            status, message = mappings[exc.category]
            mapped = HTTPException(status, message, headers={'Retry-After': '60'} if status == 429 else None)
            mapped.database_failure, mapped.code = exc, exc.code
            mapped.database_operation = exc.database_operation
            raise mapped from None


    @staticmethod
    def call(conn: Connection, name: str, args: tuple[Any, ...] = ()) -> Any:
        from psycopg import sql
        query = sql.SQL('select researchlens_private.{}({}) as result').format(sql.Identifier(name), sql.SQL(',').join(sql.Placeholder() for _ in args))
        return conn.execute(query, args).fetchone()['result']

    def close(self) -> None:
        self.pool.close()
