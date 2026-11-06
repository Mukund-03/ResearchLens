"""Administrative authentication and role-based authorization dependencies.

Provides access control for administrative endpoints, enforcing genuine authentication
via API key or Bearer tokens. Designed as a flexible dependency boundary ready for
future full-fledged JWT and role-based access control (RBAC) without modifying endpoint signatures.
"""

from __future__ import annotations

from dataclasses import dataclass
import hmac
import logging
import os
from typing import Optional

from fastapi import Header, HTTPException, Request, status

logger = logging.getLogger(__name__)

# Development admin key used when no explicit ADMIN_API_KEY is configured in .env
DEFAULT_DEV_ADMIN_KEY = "dev-admin-secret-key-change-in-prod"


@dataclass(frozen=True)
class AdminPrincipal:
    """Authenticated administrative identity.

    Enables seamless transition to multi-user RBAC by passing identity context
    into endpoint handlers without modifying URL structure.
    """

    user_id: str = "admin"
    role: str = "admin"
    is_admin: bool = True
    auth_method: str = "admin_key"


def get_configured_admin_key() -> str:
    """Resolve configured administrative API key from environment."""
    key = os.environ.get("ADMIN_API_KEY") or os.environ.get("RESEARCHLENS_ADMIN_KEY")
    if key and key.strip():
        return key.strip()
    return DEFAULT_DEV_ADMIN_KEY


async def verify_admin_access(
    request: Request,
    x_admin_key: Optional[str] = Header(None, alias="X-Admin-Key"),
    authorization: Optional[str] = Header(None, alias="Authorization"),
) -> AdminPrincipal:
    """Enforce administrative authorization on protected endpoints.

    Accepts credentials via:
    1. Header `X-Admin-Key: <key>`
    2. Header `Authorization: Bearer <key>`

    Raises HTTP 401 Unauthorized if missing, empty, or mismatched.
    Uses constant-time comparison to prevent timing attacks.
    """
    expected_key = get_configured_admin_key()

    provided_key: Optional[str] = None
    if x_admin_key and x_admin_key.strip():
        provided_key = x_admin_key.strip()
    elif authorization and authorization.strip():
        auth_str = authorization.strip()
        if auth_str.lower().startswith("bearer "):
            provided_key = auth_str[7:].strip()
        else:
            provided_key = auth_str

    if not provided_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=(
                "Administrative access requires authorization. "
                "Please provide a valid 'X-Admin-Key' or 'Authorization: Bearer <key>' header."
            ),
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Constant-time comparison
    is_valid = hmac.compare_digest(
        provided_key.encode("utf-8"),
        expected_key.encode("utf-8"),
    )

    if not is_valid:
        logger.warning(
            "Unauthorized admin access attempt to %s from IP %s",
            request.url.path,
            request.client.host if request.client else "unknown",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid administrative credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return AdminPrincipal(
        user_id="admin",
        role="admin",
        is_admin=True,
        auth_method="api_key",
    )
