from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.message import Message


class MessageRepository:
    """消息数据访问层。"""

    def __init__(self, db: Session) -> None:
        """初始化消息仓储。

        参数:
            db: 当前请求生命周期内的数据库会话。
        """
        self.db = db

    def create(self, message: Message) -> Message:
        """创建消息并持久化。"""
        self.db.add(message)
        self.db.commit()
        self.db.refresh(message)
        return message

    def save(self, message: Message) -> Message:
        """保存消息的当前修改。

        参数:
            message: 已加载并修改过的消息实体。

        返回:
            刷新后的消息实体。
        """
        self.db.commit()
        self.db.refresh(message)
        return message

    def list_by_session(self, session_id: int) -> list[Message]:
        """查询会话下的消息列表。"""
        statement = select(Message).where(Message.session_id == session_id).order_by(Message.created_at.asc())
        return list(self.db.scalars(statement).all())
