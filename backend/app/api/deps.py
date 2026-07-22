from collections.abc import Generator

from fastapi import Header, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import decode_access_token


def get_db() -> Generator:
    """获取数据库会话。

    返回:
        SQLAlchemy 会话生成器，供依赖注入使用。
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user_id(authorization: str | None = Header(default=None)) -> int:
    """从请求头中解析当前登录用户 ID。

    参数:
        authorization: Authorization 请求头。

    返回:
        当前登录用户的 ID。

    异常:
        HTTPException: 当令牌缺失、无效或过期时抛出。
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录或登录态失效")
    token = authorization.removeprefix("Bearer ").strip()
    subject = decode_access_token(token)
    if not subject:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录或登录态失效")
    return int(subject)
