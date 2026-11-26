from typing import Annotated

from pydantic import (
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from .base import Input, Password, Username


class Register(Input):
    username: Username
    email: EmailStr
    password: Password
    nickname: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)] | None = (
        None
    )

    @field_validator("username", mode="before")
    @classmethod
    def normalize_username(cls, value):
        return value.strip().lower() if isinstance(value, str) else value


class Login(Input):
    account: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class EmailInput(Input):
    email: EmailStr


class TokenInput(Input):
    token: str = Field(min_length=20, max_length=200)


class RefreshInput(Input):
    refresh_token: str = Field(min_length=20, max_length=200)


class ResetPassword(TokenInput):
    new_password: Password


class PasswordChange(Input):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: Password


class EmailChange(Input):
    email: EmailStr
    current_password: str = Field(min_length=1, max_length=128)


class ConfirmPassword(Input):
    password: str = Field(min_length=1, max_length=128)


class ProfilePatch(Input):
    nickname: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)] | None = (
        None
    )
    bio: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def non_null(self):
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("昵称和简介不能为 null；清空简介请传空字符串")
        return self
