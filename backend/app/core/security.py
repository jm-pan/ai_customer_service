from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from app.core.config import settings


def hash_password(password: str) -> str:
    """对密码进行哈希处理。

    参数:
        password: 明文密码。

    返回:
        带盐值的密码哈希字符串。
    """
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120000)
    return f"pbkdf2_sha256${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, hashed_password: str) -> bool:
    """校验明文密码是否与哈希值一致。

    参数:
        password: 明文密码。
        hashed_password: 数据库存储的密码哈希。

    返回:
        匹配时返回 True，否则返回 False。
    """
    try:
        _, salt_b64, digest_b64 = hashed_password.split("$", 2)
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120000)
        return hmac.compare_digest(actual, expected)
    except ValueError:
        return False


def create_access_token(subject: str) -> str:
    """创建简化版访问令牌。

    参数:
        subject: 令牌主题，通常为用户 ID。

    返回:
        便于本地开发使用的签名令牌字符串。
    """
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    payload = f"sub={subject};exp={int(expires_at.timestamp())}"
    signature = hashlib.sha256(f"{payload}.{settings.jwt_secret_key}".encode("utf-8")).hexdigest()
    return f"{payload};sig={signature}"


def decode_access_token(token: str) -> str | None:
    """解析并校验简化版访问令牌。

    参数:
        token: 前端传入的令牌字符串。

    返回:
        校验通过时返回 subject，失败时返回 None。
    """
    try:
        parts = dict(item.split("=", 1) for item in token.split(";") if "=" in item)
        subject = parts["sub"]
        exp = int(parts["exp"])
        sig = parts["sig"]
        payload = f"sub={subject};exp={exp}"
        expected_sig = hashlib.sha256(f"{payload}.{settings.jwt_secret_key}".encode("utf-8")).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        if datetime.now(timezone.utc).timestamp() > exp:
            return None
        return subject
    except (KeyError, ValueError):
        return None
