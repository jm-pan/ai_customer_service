from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.password_reset_token import PasswordResetToken


class PasswordResetTokenRepository:
    """密码重置令牌数据访问层。"""

    def __init__(self, db: Session) -> None:
        """初始化密码重置令牌仓储。

        参数:
            db: 当前请求生命周期内的数据库会话。
        """
        self.db = db

    def create(self, reset_token: PasswordResetToken) -> PasswordResetToken:
        """创建密码重置令牌。

        参数:
            reset_token: 待持久化的令牌实体。

        返回:
            已写入数据库的令牌实体。
        """
        self.db.add(reset_token)
        self.db.commit()
        self.db.refresh(reset_token)
        return reset_token

    def get_by_token(self, raw_token: str) -> PasswordResetToken | None:
        """按原始令牌查询重置记录。

        参数:
            raw_token: 用户提交的重置令牌。

        返回:
            命中的令牌实体；不存在时返回 None。
        """
        statement = select(PasswordResetToken).where(PasswordResetToken.reset_token == raw_token)
        return self.db.scalar(statement)

    def invalidate_active_tokens(self, user_id: int) -> None:
        """失效指定用户尚未使用的旧令牌。

        参数:
            user_id: 用户 ID。
        """
        now = datetime.now()
        tokens = list(
            self.db.scalars(
                select(PasswordResetToken).where(
                    PasswordResetToken.user_id == user_id,
                    PasswordResetToken.used_at.is_(None),
                )
            ).all()
        )
        for token in tokens:
            token.used_at = now
            self.db.add(token)
        if tokens:
            self.db.commit()

    def save(self, reset_token: PasswordResetToken) -> PasswordResetToken:
        """保存令牌实体的当前修改。

        参数:
            reset_token: 已修改的令牌实体。

        返回:
            已刷新的令牌实体。
        """
        self.db.add(reset_token)
        self.db.commit()
        self.db.refresh(reset_token)
        return reset_token
