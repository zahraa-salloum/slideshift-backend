"""Shared FastAPI dependencies: settings, database session, current user, roles."""

import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AuthenticationError, PermissionDeniedError
from app.core.security import decode_access_token
from app.db.session import session_scope
from app.models import Role, User
from app.services.mailer import Mailer

_bearer = HTTPBearer(auto_error=False)


def settings_dep(request: Request) -> Settings:
    # The settings the app was created with, not the global ones, so tests and tools
    # that build their own app get exactly the configuration they passed in.
    settings: Settings = request.app.state.settings
    return settings


async def db_dep(request: Request) -> AsyncIterator[AsyncSession]:
    async for session in session_scope(request.app.state.session_factory):
        yield session


def mailer_dep(request: Request) -> Mailer:
    mailer: Mailer = request.app.state.mailer
    return mailer


SettingsDep = Annotated[Settings, Depends(settings_dep)]
DbDep = Annotated[AsyncSession, Depends(db_dep)]
MailerDep = Annotated[Mailer, Depends(mailer_dep)]


async def current_user(
    db: DbDep,
    settings: SettingsDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("Please log in.", code="not_authenticated")
    claims = decode_access_token(settings, credentials.credentials)
    try:
        user_id = uuid.UUID(claims["sub"])
    except ValueError as exc:
        raise AuthenticationError("Invalid token.", code="invalid_token") from exc
    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise AuthenticationError("Please log in.", code="not_authenticated")
    # Tokens issued before the last password change stop working at once.
    if claims.get("ver") != user.token_version:
        raise AuthenticationError("Please log in again.", code="token_revoked")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


async def admin_user(user: CurrentUser) -> User:
    if user.role is not Role.ADMIN:
        raise PermissionDeniedError("Only admins can do this.", code="admin_only")
    return user


AdminUser = Annotated[User, Depends(admin_user)]


async def same_origin(
    settings: SettingsDep,
    origin: Annotated[str | None, Header()] = None,
    x_requested_with: Annotated[str | None, Header()] = None,
) -> None:
    """CSRF guard for endpoints authenticated by the refresh cookie.

    The cookie is SameSite=Strict already. On top of that the request must carry our
    custom header (which a cross site form can not set) and, when the browser sends an
    Origin, it must be the web client's origin.
    """
    if x_requested_with != "SlideShift":
        raise PermissionDeniedError("Missing request header.", code="csrf_failed")
    expected = str(settings.frontend_origin).rstrip("/")
    if origin is not None and origin.rstrip("/") != expected:
        raise PermissionDeniedError("Request origin not allowed.", code="csrf_failed")


SameOrigin = Depends(same_origin)
