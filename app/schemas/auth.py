from typing import Literal

from pydantic import EmailStr, Field, field_validator

from app.schemas.common import ApiModel, OutModel, Password, Text120
from app.schemas.user import UserOut


def _normalise_email(value: str) -> str:
    return value.strip().lower()


class SignupRequest(ApiModel):
    full_name: Text120
    email: EmailStr
    password: Password
    accept_terms: Literal[True] = Field(
        description="The terms and privacy notice must be accepted."
    )

    _email = field_validator("email", mode="before")(_normalise_email)


class LoginRequest(ApiModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    _email = field_validator("email", mode="before")(_normalise_email)


class ForgotPasswordRequest(ApiModel):
    email: EmailStr

    _email = field_validator("email", mode="before")(_normalise_email)


class ResetPasswordRequest(ApiModel):
    token: str = Field(min_length=20, max_length=128)
    new_password: Password


class TokenResponse(OutModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 (OAuth token type, not a secret)
    expires_in: int
    user: UserOut


class MessageResponse(OutModel):
    message: str
