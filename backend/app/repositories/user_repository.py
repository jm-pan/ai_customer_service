from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User


class UserRepository:
    """用户数据访问层。"""

    def __init__(self, db: Session) -> None:
        """初始化用户仓储。

        参数:
            db: 当前请求生命周期内的数据库会话。
        """
        self.db = db

    def get_by_email_or_phone(self, identifier: str) -> User | None:
        """按邮箱或手机号查找用户。

        参数:
            identifier: 邮箱或手机号。

        返回:
            找到则返回用户对象，否则返回 None。
        """
        statement = select(User).where((User.email == identifier) | (User.phone == identifier))
        return self.db.scalar(statement)

    def get_by_id(self, user_id: int) -> User | None:
        """按 ID 查找用户。"""
        return self.db.get(User, user_id)

    def create(self, user: User) -> User:
        """创建用户并持久化。

        参数:
            user: 待保存的用户实体。

        返回:
            已保存的用户实体。
        """
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user

    def save(self, user: User) -> User:
        """保存用户实体的当前修改。

        参数:
            user: 已加载并修改过的用户实体。

        返回:
            已刷新后的用户实体。
        """
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)
        return user
