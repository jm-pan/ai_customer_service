from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    """用户注册请求模型。"""

    email: EmailStr | None = None
    phone: str | None = None
    password: str = Field(min_length=8, max_length=64)
    nickname: str = Field(min_length=1, max_length=64)


class LoginRequest(BaseModel):
    """用户登录请求模型。"""

    email: EmailStr | None = None
    phone: str | None = None
    password: str = Field(min_length=8, max_length=64)


class AuthUserResponse(BaseModel):
    """用户身份响应模型。"""

    id: int
    email: str | None
    phone: str | None
    nickname: str
    role: str
    status: str


class TokenResponse(BaseModel):
    """令牌响应模型。"""

    token: str
    expires_in: int


class PasswordResetRequest(BaseModel):
    """找回密码请求模型。"""

    email: EmailStr | None = None
    phone: str | None = None


class PasswordResetRequestResponse(BaseModel):
    """找回密码响应模型。"""

    message: str
    reset_token: str | None = None
    expires_in: int


class PasswordResetConfirmRequest(BaseModel):
    """重置密码请求模型。"""

    reset_token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=8, max_length=64)


class ChangePasswordRequest(BaseModel):
    """修改密码请求模型。"""

    current_password: str = Field(min_length=8, max_length=64)
    new_password: str = Field(min_length=8, max_length=64)


class PasswordOperationResponse(BaseModel):
    """密码操作响应模型。"""

    message: str
