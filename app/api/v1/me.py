from datetime import UTC, datetime

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, DbDep, MailerDep, SettingsDep
from app.core.errors import AppError
from app.core.security import verify_password
from app.schemas.usage import UsageSummary
from app.schemas.user import PasswordChange, UserOut, UserUpdate
from app.services.auth_service import AuthService
from app.services.usage_service import UsageService

router = APIRouter(prefix="/me", tags=["me"])


@router.get("", response_model=UserOut)
async def read_me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)


@router.patch("", response_model=UserOut)
async def update_me(body: UserUpdate, user: CurrentUser, db: DbDep) -> UserOut:
    for key, value in body.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(user, key, value)
    await db.flush()
    return UserOut.model_validate(user)


@router.post("/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    body: PasswordChange, user: CurrentUser, db: DbDep, settings: SettingsDep, mailer: MailerDep
) -> None:
    valid, _ = verify_password(body.current_password, user.password_hash)
    if not valid:
        raise AppError("Your current password is not correct.", code="wrong_password")
    if body.new_password == body.current_password:
        raise AppError("Choose a password you have not used before.", code="password_reused")
    await AuthService(db, settings, mailer).set_password(user, body.new_password, datetime.now(UTC))


@router.get("/usage", response_model=UsageSummary)
async def my_usage(user: CurrentUser, db: DbDep, settings: SettingsDep) -> UsageSummary:
    return await UsageService(db, settings).summary(user)
