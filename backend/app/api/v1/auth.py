import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id, get_db
from app.core.config import settings
from app.core.security import create_access_token, hash_password, verify_password
from app.models.password_reset_token import PasswordResetToken
from app.models.user import User
from app.repositories.password_reset_token_repository import PasswordResetTokenRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import (
    AuthUserResponse,
    ChangePasswordRequest,
    LoginRequest,
    PasswordOperationResponse,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    PasswordResetRequestResponse,
    RegisterRequest,
    TokenResponse,
)

router = APIRouter()


@router.post("/register", response_model=TokenResponse)
async def register_user(
    payload: RegisterRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """用户注册接口。

    参数:
        payload: 用户注册请求体。
        db: 数据库会话。

    返回:
        包含登录令牌的响应对象。
    """
    if not payload.email and not payload.phone:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="邮箱或手机号至少填写一项",
        )

    repository = UserRepository(db)
    identifier = payload.email or payload.phone
    if identifier and repository.get_by_email_or_phone(identifier):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="用户已存在")

    user = User(
        email=payload.email,
        phone=payload.phone,
        password_hash=hash_password(payload.password),
        nickname=payload.nickname,
        role="user",
        status="active",
    )
    created_user = repository.create(user)
    token = create_access_token(str(created_user.id))
    return TokenResponse(token=token, expires_in=settings.jwt_expire_minutes)


@router.post("/login", response_model=TokenResponse)
async def login_user(
    payload: LoginRequest,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """用户登录接口。

    参数:
        payload: 用户登录请求体。
        db: 数据库会话。

    返回:
        包含登录令牌的响应对象。
    """
    if not payload.email and not payload.phone:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="邮箱或手机号至少填写一项",
        )

    repository = UserRepository(db)
    identifier = payload.email or payload.phone or ""
    user = repository.get_by_email_or_phone(identifier)
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")

    if user.status != "active":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="账户不可用")

    token = create_access_token(str(user.id))
    return TokenResponse(token=token, expires_in=settings.jwt_expire_minutes)


@router.get("/me", response_model=AuthUserResponse)
async def get_current_user(
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> AuthUserResponse:
    """获取当前登录用户信息。

    参数:
        user_id: 当前登录用户 ID。
        db: 数据库会话。

    返回:
        当前登录用户的身份信息。
    """
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    return AuthUserResponse(
        id=user.id,
        email=user.email,
        phone=user.phone,
        nickname=user.nickname,
        role=user.role,
        status=user.status,
    )


@router.post("/forgot-password", response_model=PasswordResetRequestResponse)
async def request_password_reset(
    payload: PasswordResetRequest,
    db: Session = Depends(get_db),
) -> PasswordResetRequestResponse:
    """申请密码重置令牌。

    参数:
        payload: 找回密码请求体。
        db: 数据库会话。

    返回:
        密码重置申请结果。本地开发环境会返回 reset_token，生产环境应改为短信或邮件发送。
    """
    if not payload.email and not payload.phone:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="邮箱或手机号至少填写一项")

    identifier = payload.email or payload.phone or ""
    user_repository = UserRepository(db)
    token_repository = PasswordResetTokenRepository(db)
    user = user_repository.get_by_email_or_phone(identifier)
    generic_message = "如果账号存在，系统已生成密码重置凭据。"
    if not user:
        return PasswordResetRequestResponse(
            message=generic_message,
            reset_token=None,
            expires_in=settings.password_reset_expire_minutes,
        )

    token_repository.invalidate_active_tokens(user.id)
    raw_token = secrets.token_urlsafe(32)
    token_repository.create(
        PasswordResetToken(
            user_id=user.id,
            reset_token=raw_token,
            expires_at=datetime.now() + timedelta(minutes=settings.password_reset_expire_minutes),
        )
    )
    return PasswordResetRequestResponse(
        message="本地开发环境已生成重置令牌，生产环境应通过短信或邮件发送。",
        reset_token=raw_token if settings.debug else None,
        expires_in=settings.password_reset_expire_minutes,
    )


@router.post("/reset-password", response_model=PasswordOperationResponse)
async def reset_password(
    payload: PasswordResetConfirmRequest,
    db: Session = Depends(get_db),
) -> PasswordOperationResponse:
    """使用重置令牌设置新密码。

    参数:
        payload: 重置密码请求体。
        db: 数据库会话。

    返回:
        密码重置结果。
    """
    token_repository = PasswordResetTokenRepository(db)
    user_repository = UserRepository(db)
    reset_token = token_repository.get_by_token(payload.reset_token)
    now = datetime.now()
    if reset_token is None or reset_token.used_at is not None or reset_token.expires_at < now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="重置令牌无效或已过期")

    user = user_repository.get_by_id(reset_token.user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")

    user.password_hash = hash_password(payload.new_password)
    user_repository.save(user)
    reset_token.used_at = now
    token_repository.save(reset_token)
    return PasswordOperationResponse(message="密码已重置，请使用新密码登录")


@router.post("/change-password", response_model=PasswordOperationResponse)
async def change_password(
    payload: ChangePasswordRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> PasswordOperationResponse:
    """修改当前登录用户密码。

    参数:
        payload: 修改密码请求体。
        user_id: 当前登录用户 ID。
        db: 数据库会话。

    返回:
        修改结果。
    """
    repository = UserRepository(db)
    user = repository.get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="当前密码不正确")

    user.password_hash = hash_password(payload.new_password)
    repository.save(user)
    return PasswordOperationResponse(message="密码已修改，请重新登录")
