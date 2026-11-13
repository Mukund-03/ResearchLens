"""Bounded, metadata-only operational events and defense-in-depth redaction."""
from __future__ import annotations

import logging
import os
import re
from typing import Any


def redact(value: str, limit: int = 512) -> str:
    text = str(value)
    for name, secret in os.environ.items():
        if any(part in name.upper() for part in ('KEY', 'SECRET', 'PASSWORD', 'TOKEN', 'DATABASE_URL')) and len(secret) >= 8:
            text = text.replace(secret, '[REDACTED]')
    text = re.sub(r'(?:gsk_|sb_secret_)[A-Za-z0-9_-]+', '[REDACTED]', text)
    text = re.sub(r'\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+', '[REDACTED]', text)
    text = re.sub(r'(?i)\b(Bearer|Basic)\s+[^\s,;]+', r'\1 [REDACTED]', text)
    text = re.sub(r'(?i)([a-z][a-z0-9+.-]*://)[^\s/@]+:[^\s/@]+@', r'\1[REDACTED]@', text)
    text = re.sub(r'''(?ix)(["']?(?:api[_-]?key|authorization|password|secret|access_token|refresh_token|recovery_token|token_hash)["']?\s*[:=]\s*)(?:["'][^"']*["']|[^\s&,;}]+)''', r'\1[REDACTED]', text)
    text = re.sub(r'(?i)([?&](?:code|token)\s*=)[^\s&#]+',r'\1[REDACTED]',text)
    return text[:limit].replace('\r', ' ').replace('\n', ' ')


FIELDS = frozenset(('request_id', 'job_id', 'user_id', 'document_id', 'stage', 'duration',
                    'outcome', 'retry_count', 'code', 'provider', 'error_type', 'count'))


def safe_event(logger: logging.Logger, event: str, level: int = logging.INFO, **metadata: Any) -> None:
    fields = []
    for key, value in metadata.items():
        if key not in FIELDS or value is None:
            continue
        fields.append(key + '=' + redact(str(value), 100))
    logger.log(level, '%s %s', redact(event, 60), ' '.join(fields)[:1000])


class PrivacyFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg, record.args = redact(record.getMessage(), 1500), ()
        if record.exc_info:
            record.msg += ' error_type=' + record.exc_info[0].__name__[:80]
            record.exc_info, record.exc_text = None, None
        record.stack_info = None
        return True


def configure_logging() -> None:
    for handler in logging.getLogger().handlers:
        if not any(isinstance(item, PrivacyFilter) for item in handler.filters):
            handler.addFilter(PrivacyFilter())
    # Provider SDK debug logging can include request messages and response bodies.
    for name in ('openai', 'httpcore'):
        logging.getLogger(name).setLevel(logging.WARNING)


class TelemetryStoreError(RuntimeError):
    """A missing/corrupt/unavailable store must not look like empty success."""

    def __init__(self) -> None:
        super().__init__('Telemetry storage is unavailable or corrupt.')
