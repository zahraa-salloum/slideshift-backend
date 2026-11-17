"""Password hashing, access tokens and opaque tokens.

* Passwords: Argon2id through pwdlib, with automatic rehash when parameters change.
* Access tokens: short lived JWTs (HS256) with issuer, audience, expiry and a type claim.
  The web client keeps them in memory only.
* Refresh and password reset tokens: random opaque strings. Only their SHA-256 hash is
  stored, so a database leak does not leak usable tokens.
"""

import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from pwdlib import PasswordHash

from app.core.config import Settings
from app.core.errors import AuthenticationError

_password_hash = PasswordHash.recommended()

# A real hash of a random string. Used to spend the same time on unknown emails as on
# known ones, so login timing does not reveal which emails have accounts.
_DUMMY_HASH = _password_hash.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str | None) -> tuple[bool, str | None]:
    """Return (valid, new_hash). `new_hash` is set when the stored hash should be upgraded."""
    if password_hash is None:
        _password_hash.verify(password, _DUMMY_HASH)
        return False, None
    return _password_hash.verify_and_update(password, password_hash)


def create_access_token(
    settings: Settings, user_id: uuid.UUID, role: str, version: int
) -> tuple[str, int]:
    now = datetime.now(UTC)
    expires_in = settings.access_token_minutes * 60
    claims: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "typ": "access",
        "ver": version,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": now,
        "nbf": now,
        "exp": now + timedelta(seconds=expires_in),
        "jti": secrets.token_hex(8),
    }
    token = jwt.encode(claims, settings.jwt_secret.get_secret_value(), settings.jwt_algorithm)
    return token, expires_in


def decode_access_token(settings: Settings, token: str) -> dict[str, Any]:
    try:
        claims: dict[str, Any] = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[settings.jwt_algorithm],  # never trust the header's alg
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": ["exp", "iat", "sub", "typ", "ver"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Your session expired.", code="token_expired") from exc
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Invalid token.", code="invalid_token") from exc
    if claims.get("typ") != "access":
        raise AuthenticationError("Invalid token.", code="invalid_token")
    return claims


def new_opaque_token() -> tuple[str, str]:
    """Return (token for the client, hash to store)."""
    token = secrets.token_urlsafe(32)
    return token, hash_opaque_token(token)


def hash_opaque_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def tokens_match(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


PAGE_TOKEN_MINUTES = 30


def create_page_token(
    settings: Settings, user_id: uuid.UUID, project_id: uuid.UUID, kind: str = "page"
) -> str:
    """A short lived token for loading one project's generated pages and slide images.

    Generated pages load in a sandboxed iframe, which can not send the bearer token, so the
    page URL carries this token instead. It only opens pages of this project, read only.
    `kind` "deck" makes one for the slide pictures of an uploaded deck (`project_id` is
    then the deck id); a token of one kind never opens the other.
    """
    now = datetime.now(UTC)
    claims: dict[str, Any] = {
        "sub": str(user_id),
        "pid": str(project_id),
        "typ": kind,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": now,
        "exp": now + timedelta(minutes=PAGE_TOKEN_MINUTES),
    }
    return jwt.encode(claims, settings.jwt_secret.get_secret_value(), settings.jwt_algorithm)


PREVIEWS = "previews"


def create_previews_token(settings: Settings, user_id: uuid.UUID) -> str:
    """A short lived token for the preview pictures of a lecturer's project cards. An <img> can
    not send the bearer token, so its address carries this. It opens only the first slide or
    screen picture of the lecturer's own projects (the endpoint checks the owner)."""
    return create_page_token(settings, user_id, user_id, PREVIEWS)


def decode_previews_token(settings: Settings, token: str) -> uuid.UUID:
    """Return the user id if the token is a valid previews token."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": ["exp", "sub", "typ", "pid"]},
        )
    except jwt.PyJWTError as exc:
        raise AuthenticationError("This picture link expired.", code="page_token_invalid") from exc
    if claims.get("typ") != PREVIEWS or claims.get("pid") != claims.get("sub"):
        raise AuthenticationError("This picture link is not valid.", code="page_token_invalid")
    return uuid.UUID(str(claims["sub"]))


def decode_page_token(
    settings: Settings, token: str, project_id: uuid.UUID, kind: str = "page"
) -> uuid.UUID:
    """Return the user id if the token is a valid page token for this project."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": ["exp", "sub", "typ", "pid"]},
        )
    except jwt.PyJWTError as exc:
        raise AuthenticationError("This page link expired.", code="page_token_invalid") from exc
    if claims.get("typ") != kind or claims.get("pid") != str(project_id):
        raise AuthenticationError("This page link is not valid.", code="page_token_invalid")
    return uuid.UUID(str(claims["sub"]))
