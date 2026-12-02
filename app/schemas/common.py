"""Reusable field types. Every string from a client is trimmed, length limited and free
of control characters before it reaches a service."""

import re
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    PlainSerializer,
    StringConstraints,
    model_validator,
)

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
_PASSWORD_DIGIT = re.compile(r"\d")
_PASSWORD_LETTER = re.compile(r"[^\W\d_]")


def _no_control_chars(value: str) -> str:
    if _CONTROL_CHARS.search(value):
        raise ValueError("must not contain control characters")
    return value


def _hex_color(value: str) -> str:
    if not _HEX_COLOR.match(value):
        raise ValueError("must be a colour like #0b6e85")
    return value.lower()


def _password_policy(value: str) -> str:
    if not _PASSWORD_DIGIT.search(value) or not _PASSWORD_LETTER.search(value):
        raise ValueError("must have at least 8 characters, with a letter and a number")
    return value


_Clean = AfterValidator(_no_control_chars)

Text32 = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32), _Clean
]
Text120 = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120), _Clean
]
# Like Text120, but may be empty (a field the user clears).
OptionalText120 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120), _Clean]
Text200 = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200), _Clean
]


HexColor = Annotated[str, AfterValidator(_hex_color)]

# 128 caps Argon2 work per request; the policy matches the hint in the sign up form.
Password = Annotated[
    str, StringConstraints(min_length=8, max_length=128), AfterValidator(_password_policy)
]


class ApiModel(BaseModel):
    """Base for request bodies: unknown fields are rejected, not silently ignored."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class OutModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    @model_validator(mode="after")
    def _times_are_utc(self) -> "OutModel":
        """The database keeps UTC times without a zone. Sent as they were, a browser read them as
        local time, and a
        run that had just started showed 'Running for 124 minutes' in Beirut (UTC+2). They leave
        marked as UTC."""
        for name, value in self.__dict__.items():
            if isinstance(value, datetime) and value.tzinfo is None:
                object.__setattr__(self, name, value.replace(tzinfo=UTC))
        return self


# Money leaves the API as a string ("7.40") so no float rounding happens in transit.
Money = Annotated[Decimal, PlainSerializer(lambda v: f"{v:.2f}", return_type=str)]
# Small amounts such as the cost of one slide ("0.020").
Money3 = Annotated[Decimal, PlainSerializer(lambda v: f"{v:.3f}", return_type=str)]
