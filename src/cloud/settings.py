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
    load_dotenv(PROJECT_ROOT / '.env', override=False, encoding='utf-8-sig')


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

    @classmethod
    def from_env(cls) -> Settings:
        load_environment()
        return cls(os.getenv('SUPABASE_URL', '').strip().rstrip('/'),
                   os.getenv('SUPABASE_PUBLISHABLE_KEY', '').strip(),
                   os.getenv('DATABASE_URL', '').strip(),
                   os.getenv('WORKER_DATABASE_URL', '').strip(),
                   os.getenv('SUPABASE_SECRET_KEY', '').strip())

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

    def require_api(self) -> None:
        self._require('backend', {'SUPABASE_URL': self.supabase_url,
                      'SUPABASE_PUBLISHABLE_KEY': self.publishable_key,
                      'DATABASE_URL': self.database_url, 'SUPABASE_SECRET_KEY': self.secret_key},
                      'DATABASE_URL', 'researchlens_api')

    def require_worker(self) -> None:
        self._require('worker', {'SUPABASE_URL': self.supabase_url,
                      'WORKER_DATABASE_URL': self.worker_database_url,
                      'SUPABASE_SECRET_KEY': self.secret_key}, 'WORKER_DATABASE_URL', 'researchlens_worker')

    def require_database(self, worker: bool = False) -> None:
        """Read-only connection probes do not require a Storage/Auth admin key."""
        name, url, role = (('WORKER_DATABASE_URL', self.worker_database_url, 'researchlens_worker') if worker
                           else ('DATABASE_URL', self.database_url, 'researchlens_api'))
        self._require('database', {'SUPABASE_URL': self.supabase_url, name: url}, name, role)
