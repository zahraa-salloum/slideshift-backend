import uuid

from pydantic import EmailStr

from app.models.enums import Role, ThemePreference
from app.schemas.common import ApiModel, OutModel, Password, Text120


class UserOut(OutModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: Role
    theme: ThemePreference


class UserUpdate(ApiModel):
    full_name: Text120 | None = None
    theme: ThemePreference | None = None


class PasswordChange(ApiModel):
    current_password: str
    new_password: Password
