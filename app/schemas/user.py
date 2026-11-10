import uuid

from pydantic import EmailStr

from app.models.enums import Role, ThemePreference
from app.schemas.common import ApiModel, OptionalText120, OutModel, Password, Text120


class UserOut(OutModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: Role
    theme: ThemePreference
    university: str = ""
    department: str = ""
    has_photo: bool = False


class UserUpdate(ApiModel):
    full_name: Text120 | None = None
    university: OptionalText120 | None = None
    department: OptionalText120 | None = None
    theme: ThemePreference | None = None


class PasswordChange(ApiModel):
    current_password: str
    new_password: Password
