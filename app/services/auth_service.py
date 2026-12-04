"""Sign up, log in, token refresh with rotation, log out and password reset."""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, AuthenticationError, ConflictError
from app.core.security import (
    create_access_token,
    hash_opaque_token,
    hash_password,
    new_opaque_token,
    verify_password,
)
from app.models import PasswordResetToken, RefreshToken, User
from app.services.mailer import Email, Mailer

logger = logging.getLogger(__name__)

INVALID_LOGIN = "Email or password is incorrect."
INVALID_RESET = "This reset link is no longer valid. Ask for a new one."
ROTATION_GRACE = timedelta(seconds=10)


@dataclass(frozen=True)
class IssuedTokens:
    access_token: str
    expires_in: int
    refresh_token: str
    user: User


def _aware(value: datetime) -> datetime:
    # SQLite returns naive datetimes; PostgreSQL returns aware ones. Treat naive as UTC.
    return value if value.tzinfo else value.replace(tzinfo=UTC)


class AuthService:
    def __init__(self, db: AsyncSession, settings: Settings, mailer: Mailer) -> None:
        self.db = db
        self.settings = settings
        self.mailer = mailer

    async def _user_by_email(self, email: str) -> User | None:
        result = await self.db.execute(select(User).where(User.email == email.lower()))
        return result.scalar_one_or_none()

    async def signup(self, full_name: str, email: str, password: str) -> IssuedTokens:
        if await self._user_by_email(email):
            raise ConflictError("An account already uses this email.", code="email_taken")
        user = User(full_name=full_name, email=email.lower(), password_hash=hash_password(password))
        self.db.add(user)
        await self.db.flush()
        logger.info("user_signed_up", extra={"user_id": str(user.id)})
        return await self._issue(user, family_id=uuid.uuid4())

    async def login(self, email: str, password: str) -> IssuedTokens:
        user = await self._user_by_email(email)
        valid, new_hash = verify_password(password, user.password_hash if user else None)
        if not user or not valid or not user.is_active:
            logger.info("login_failed")
            raise AuthenticationError(INVALID_LOGIN, code="invalid_credentials")
        if new_hash:
            user.password_hash = new_hash
        logger.info("login_succeeded", extra={"user_id": str(user.id)})
        return await self._issue(user, family_id=uuid.uuid4())

    async def refresh(self, raw_token: str | None) -> IssuedTokens:
        if not raw_token:
            raise AuthenticationError("Please log in.", code="no_session")
        result = await self.db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == hash_opaque_token(raw_token))
        )
        token = result.scalar_one_or_none()
        now = datetime.now(UTC)
        if token is None:
            raise AuthenticationError("Please log in.", code="invalid_session")
        if token.revoked_at is not None:
            renewed_moments_ago = now - _aware(token.revoked_at) < ROTATION_GRACE
            if renewed_moments_ago and await self._family_is_live(token.family_id, now):
                # The token was renewed seconds ago, but its new cookie never reached the
                # browser (the page reloaded during the request) or another tab renewed at
                # the same moment. Renew again in the same family instead of logging out.
                # A family with no live token was ended on purpose (log out, password
                # change, theft), so that case falls through to the revocation below.
                user = await self.db.get(User, token.user_id)
                if user is None or not user.is_active:
                    raise AuthenticationError("Please log in.", code="invalid_session")
                logger.info("refresh_token_renewed_again", extra={"user_id": str(user.id)})
                return await self._issue(user, family_id=token.family_id)
            # A rotated token came back: someone replayed it. End every session in its family.
            await self._revoke_family(token.family_id, now)
            # Commit now: the error below makes the request scope roll back, and the
            # revocation must survive it.
            await self.db.commit()
            logger.warning("refresh_token_reuse", extra={"user_id": str(token.user_id)})
            raise AuthenticationError("Please log in again.", code="session_revoked")
        if _aware(token.expires_at) <= now:
            raise AuthenticationError("Your session expired.", code="session_expired")
        user = await self.db.get(User, token.user_id)
        if user is None or not user.is_active:
            raise AuthenticationError("Please log in.", code="invalid_session")
        token.revoked_at = now
        return await self._issue(user, family_id=token.family_id)

    async def _family_is_live(self, family_id: uuid.UUID, now: datetime) -> bool:
        """True while one token of this login is still usable, so the login was not ended."""
        rows = await self.db.execute(
            select(RefreshToken.expires_at).where(
                RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None)
            )
        )
        return any(_aware(expires) > now for (expires,) in rows.all())

    async def logout(self, raw_token: str | None) -> None:
        if not raw_token:
            return
        result = await self.db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == hash_opaque_token(raw_token))
        )
        token = result.scalar_one_or_none()
        if token:
            await self._revoke_family(token.family_id, datetime.now(UTC))
            # End the access tokens too: another tab of the same browser holds one that would
            # otherwise read and save for up to 15 minutes after the logout (row 469). Other
            # devices keep their own session and renew their access token on the next call.
            user = await self.db.get(User, token.user_id)
            if user is not None:
                user.token_version += 1
            logger.info("logged_out", extra={"user_id": str(token.user_id)})

    async def request_password_reset(self, email: str) -> None:
        """Always behaves the same whether or not the account exists."""
        user = await self._user_by_email(email)
        if user is None or not user.is_active:
            logger.info("password_reset_unknown_email")
            return
        now = datetime.now(UTC)
        await self.db.execute(
            update(PasswordResetToken)
            .where(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
            .values(used_at=now)
        )
        raw, digest = new_opaque_token()
        minutes = self.settings.password_reset_minutes
        self.db.add(
            PasswordResetToken(
                user_id=user.id, token_hash=digest, expires_at=now + timedelta(minutes=minutes)
            )
        )
        # The token travels in the URL fragment, which browsers never send to servers.
        link = f"{str(self.settings.frontend_origin).rstrip('/')}/reset-password#token={raw}"
        await self.mailer.send(
            Email(
                to=user.email,
                subject="Reset your SlideShift password",
                body=(
                    f"Hello {user.full_name},\n\nSet a new password here: {link}\n\n"
                    f"The link works for {minutes} minutes. If you did not ask for it, "
                    "you can ignore this email."
                ),
            )
        )
        logger.info("password_reset_sent", extra={"user_id": str(user.id)})

    async def reset_password(self, raw_token: str, new_password: str) -> IssuedTokens:
        result = await self.db.execute(
            select(PasswordResetToken).where(
                PasswordResetToken.token_hash == hash_opaque_token(raw_token)
            )
        )
        reset = result.scalar_one_or_none()
        now = datetime.now(UTC)
        if reset is None or reset.used_at is not None or _aware(reset.expires_at) <= now:
            raise AppError(INVALID_RESET, code="invalid_reset_token")
        user = await self.db.get(User, reset.user_id)
        if user is None or not user.is_active:
            raise AppError(INVALID_RESET, code="invalid_reset_token")
        same, _ = verify_password(new_password, user.password_hash)
        if same:
            raise AppError("Choose a password you have not used before.", code="password_reused")
        reset.used_at = now
        await self.set_password(user, new_password, now)
        return await self._issue(user, family_id=uuid.uuid4())

    async def set_password(self, user: User, new_password: str, now: datetime) -> None:
        """Change the password and end every existing session of this user."""
        user.password_hash = hash_password(new_password)
        user.password_changed_at = now
        user.token_version += 1
        await self.db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        logger.info("password_changed", extra={"user_id": str(user.id)})

    async def _issue(self, user: User, family_id: uuid.UUID) -> IssuedTokens:
        access, expires_in = create_access_token(
            self.settings, user.id, user.role.value, user.token_version
        )
        raw, digest = new_opaque_token()
        self.db.add(
            RefreshToken(
                user_id=user.id,
                family_id=family_id,
                token_hash=digest,
                expires_at=datetime.now(UTC) + timedelta(days=self.settings.refresh_token_days),
            )
        )
        await self.db.flush()
        return IssuedTokens(
            access_token=access, expires_in=expires_in, refresh_token=raw, user=user
        )

    async def _revoke_family(self, family_id: uuid.UUID, now: datetime) -> None:
        await self.db.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
