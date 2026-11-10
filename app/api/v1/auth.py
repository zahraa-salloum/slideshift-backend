from typing import Annotated

from fastapi import APIRouter, Cookie, Request, Response, status

from app.api.deps import DbDep, MailerDep, SameOrigin, SettingsDep
from app.core.config import Settings
from app.core.rate_limit import limiter, login_limit, reset_limit, signup_limit
from app.schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    MessageResponse,
    ResetPasswordRequest,
    SignupRequest,
    TokenResponse,
)
from app.schemas.user import UserOut
from app.services.auth_service import AuthService, IssuedTokens

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "ss_refresh"
RESET_SENT = "If an account uses this email, a reset link is on its way. It works for {m} minutes."


def _cookie_path(settings: Settings) -> str:
    return f"{settings.api_prefix}/auth"


def _respond(response: Response, settings: Settings, issued: IssuedTokens) -> TokenResponse:
    # The refresh token never reaches JavaScript: HttpOnly, SameSite=Strict, scoped to /auth.
    response.set_cookie(
        REFRESH_COOKIE,
        issued.refresh_token,
        max_age=settings.refresh_token_days * 86_400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path=_cookie_path(settings),
    )
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(
        access_token=issued.access_token,
        expires_in=issued.expires_in,
        user=UserOut.model_validate(issued.user),
    )


@router.post("/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit(signup_limit)
async def signup(
    request: Request,
    body: SignupRequest,
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    mailer: MailerDep,
) -> TokenResponse:
    issued = await AuthService(db, settings, mailer).signup(
        body.full_name, body.email, body.password
    )
    return _respond(response, settings, issued)


@router.post("/login", response_model=TokenResponse)
@limiter.limit(login_limit)
async def login(
    request: Request,
    body: LoginRequest,
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    mailer: MailerDep,
) -> TokenResponse:
    issued = await AuthService(db, settings, mailer).login(body.email, body.password)
    return _respond(response, settings, issued)


@router.post("/refresh", response_model=TokenResponse, dependencies=[SameOrigin])
async def refresh(
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    mailer: MailerDep,
    refresh_cookie: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
) -> TokenResponse:
    issued = await AuthService(db, settings, mailer).refresh(refresh_cookie)
    return _respond(response, settings, issued)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, dependencies=[SameOrigin])
async def logout(
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    mailer: MailerDep,
    refresh_cookie: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
) -> Response:
    await AuthService(db, settings, mailer).logout(refresh_cookie)
    response.status_code = status.HTTP_204_NO_CONTENT
    response.delete_cookie(
        REFRESH_COOKIE,
        path=_cookie_path(settings),
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )
    return response


@router.post(
    "/forgot-password", response_model=MessageResponse, status_code=status.HTTP_202_ACCEPTED
)
@limiter.limit(reset_limit)
async def forgot_password(
    request: Request,
    body: ForgotPasswordRequest,
    db: DbDep,
    settings: SettingsDep,
    mailer: MailerDep,
) -> MessageResponse:
    await AuthService(db, settings, mailer).request_password_reset(body.email)
    return MessageResponse(message=RESET_SENT.format(m=settings.password_reset_minutes))


@router.post("/reset-password", response_model=TokenResponse)
@limiter.limit(reset_limit)
async def reset_password(
    request: Request,
    body: ResetPasswordRequest,
    response: Response,
    db: DbDep,
    settings: SettingsDep,
    mailer: MailerDep,
) -> TokenResponse:
    issued = await AuthService(db, settings, mailer).reset_password(body.token, body.new_password)
    return _respond(response, settings, issued)
