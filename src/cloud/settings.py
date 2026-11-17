"""Validated server configuration. Secrets are never serialized to API responses."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlparse

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class ConfigurationError(RuntimeError):
    """An operator-facing error containing variable names, never their values."""


def load_environment() -> None:
    """Load the project .env, preserving values supplied by the process/host."""
    if application_environment() != 'production':
        load_dotenv(PROJECT_ROOT / '.env', override=False, encoding='utf-8-sig')


def application_environment() -> str:
    value = os.getenv('APP_ENV', 'development').strip().lower()
    if value not in ('development', 'production'):
        raise ConfigurationError('APP_ENV must be development or production.')
    return value


@dataclass(frozen=True)
class Settings:
    supabase_url: str = field(repr=False)
    publishable_key: str = field(repr=False)
    database_url: str = field(repr=False)
    worker_database_url: str = field(repr=False)
    secret_key: str = field(repr=False)
    max_pdf_bytes: int = 50_000_000
    max_pages: int = 100
    parser_timeout: int = 300
    parser_memory_mb: int = 4096
    max_asset_bytes: int = 10_000_000
    parser_cpu_seconds: int = 300
    max_page_points: int = 2000
    max_page_pixels: int = 16_000_000
    max_render_pixels: int = 200_000_000
    max_parser_output_bytes: int = 64_000_000
    max_staging_bytes: int = 200_000_000
    max_assets: int = 512
    parser_staging_root: str = ''
    parser_model_cache: str = ''
    record_search_evaluations: bool = False
    ingestion_timeout: int = 1200
    environment: str = 'development'

    @classmethod
    def from_env(cls) -> Settings:
        load_environment()
        return cls(os.getenv('SUPABASE_URL', '').strip().rstrip('/'),
                   os.getenv('SUPABASE_PUBLISHABLE_KEY', '').strip(),
                   os.getenv('DATABASE_URL', '').strip(),
                   os.getenv('WORKER_DATABASE_URL', '').strip(),
                   os.getenv('SUPABASE_SECRET_KEY', '').strip(),
                   max_pages=env_integer('PARSER_MAX_PAGES',100,1,100),
                   parser_timeout=env_integer('PARSER_TIMEOUT_SECONDS',300,10,300),
                   parser_memory_mb=env_integer('PARSER_MEMORY_MB',4096,512,4096),
                   parser_cpu_seconds=env_integer('PARSER_CPU_SECONDS',300,10,300),
                   parser_staging_root=os.getenv('PARSER_STAGING_ROOT','').strip(),
                   parser_model_cache=os.getenv('PARSER_MODEL_CACHE','').strip(),
                   record_search_evaluations=env_boolean('RECORD_SEARCH_EVALUATIONS',False),
                   ingestion_timeout=env_integer('INGESTION_TIMEOUT_SECONDS',1200,60,1800),
                   environment=application_environment())

    def _require(self, component: str, values: dict[str, str], database_name: str, role: str) -> None:
        missing = [name for name, value in values.items() if not value]
        if missing:
            raise ConfigurationError(
                f'Supabase {component} configuration is incomplete. Missing: {", ".join(missing)}. '
                'Set these in the project-root .env or process environment; .env.example is not loaded.'
            )
        placeholders = [name for name, value in values.items() if value.startswith('YOUR_')
                        or any(marker in value for marker in ('PROJECT_REF', 'URL_ENCODED_PASSWORD', 'SESSION_POOLER_HOST'))]
        if placeholders:
            raise ConfigurationError(f'Replace the example placeholders in: {", ".join(placeholders)}. Edit the real project-root .env privately.')
        try:
            project = urlparse(self.supabase_url)
            valid_project = (project.scheme == 'https' and project.hostname and not project.username
                             and not project.password and project.path in ('', '/')
                             and not project.query and not project.fragment)
            _ = project.port
            database = urlparse(values[database_name])
            username = unquote(database.username or '')
            valid_database = (database.scheme in ('postgres', 'postgresql') and database.hostname
                              and database.path not in ('', '/'))
            _ = database.port  # Validate an explicitly supplied port without requiring one.
        except ValueError:
            raise ConfigurationError('Invalid Supabase URL or PostgreSQL connection URL.') from None
        if not valid_project:
            raise ConfigurationError('SUPABASE_URL must be an HTTPS project URL without credentials, query or path.')
        if not valid_database:
            raise ConfigurationError(f'{database_name} must be a PostgreSQL connection URL with host and database.')
        if username not in (role, role + '.' + (project.hostname or '').split('.')[0]):
            raise ConfigurationError(f'{database_name} must use the restricted {role} login (with project suffix for the pooler).')
        if self.environment == 'production':
            from urllib.parse import parse_qs
            mode = parse_qs(database.query).get('sslmode', [os.getenv('PGSSLMODE', '')])[-1]
            if mode != 'verify-full':
                raise ConfigurationError(f'{database_name} must use sslmode=verify-full in production.')

    def require_api(self) -> None:
        self._require('backend', {'SUPABASE_URL': self.supabase_url,
                      'SUPABASE_PUBLISHABLE_KEY': self.publishable_key,
                      'DATABASE_URL': self.database_url, 'SUPABASE_SECRET_KEY': self.secret_key},
                      'DATABASE_URL', 'researchlens_api')
        if self.environment == 'production':
            frontend_origins()
            require_provider_keys('JINA_API_KEY', 'GROQ_API_KEY')

    def require_worker(self) -> None:
        self._require('worker', {'SUPABASE_URL': self.supabase_url,
                      'WORKER_DATABASE_URL': self.worker_database_url,
                      'SUPABASE_SECRET_KEY': self.secret_key}, 'WORKER_DATABASE_URL', 'researchlens_worker')
        if self.environment == 'production':
            require_provider_keys('JINA_API_KEY')
            if not self.parser_model_cache or not Path(self.parser_model_cache).is_absolute():
                raise ConfigurationError('PARSER_MODEL_CACHE must be an absolute offline model directory in production.')
            if not self.parser_staging_root or not Path(self.parser_staging_root).is_absolute():
                raise ConfigurationError('PARSER_STAGING_ROOT must be an absolute bounded temporary directory in production.')

    def require_database(self, worker: bool = False) -> None:
        """Read-only connection probes do not require a Storage/Auth admin key."""
        name, url, role = (('WORKER_DATABASE_URL', self.worker_database_url, 'researchlens_worker') if worker
                           else ('DATABASE_URL', self.database_url, 'researchlens_api'))
        self._require('database', {'SUPABASE_URL': self.supabase_url, name: url}, name, role)


def env_integer(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        raise ConfigurationError(name + ' must be an integer.') from None
    if not minimum <= value <= maximum:
        raise ConfigurationError(f'{name} must be between {minimum} and {maximum}.')
    return value


def env_boolean(name: str, default: bool) -> bool:
    value = os.getenv(name, str(default)).lower()
    if value not in ('true', 'false'):
        raise ConfigurationError(name + ' must be true or false.')
    return value == 'true'


def frontend_origins() -> list[str]:
    values = os.getenv('FRONTEND_ORIGINS','http://localhost:5173,http://127.0.0.1:5173').split(',')
    origins = []
    for value in values:
        value = value.strip()
        if not value:
            continue
        try:
            parsed = urlparse(value)
            valid = (parsed.scheme in ('http','https') and parsed.hostname and not parsed.username
                     and not parsed.password and not parsed.query and not parsed.fragment and not parsed.path
                     and '*' not in value)
            _ = parsed.port
        except ValueError:
            valid = False
        if not valid:
            raise ConfigurationError('FRONTEND_ORIGINS must contain exact HTTP(S) origins without paths or wildcards.')
        if application_environment() == 'production' and (parsed.scheme != 'https' or parsed.hostname in ('localhost', '127.0.0.1', '::1')):
            raise ConfigurationError('FRONTEND_ORIGINS must contain deployed HTTPS origins in production.')
        origins.append(value)
    if application_environment() == 'production' and not origins:
        raise ConfigurationError('FRONTEND_ORIGINS is required in production.')
    return origins


def require_provider_keys(*names: str) -> None:
    missing = [name for name in names if not os.getenv(name, '').strip() or os.getenv(name, '').strip().startswith('YOUR_')]
    if missing:
        raise ConfigurationError('Production provider configuration is incomplete. Set: ' + ', '.join(missing))
