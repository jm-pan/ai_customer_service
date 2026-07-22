from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.message_reference import MessageReference


class MessageReferenceRepository:
    """消息引用数据访问层。"""

    def __init__(self, db: Session) -> None:
        """初始化消息引用仓储。

        参数:
            db: 当前请求生命周期内的数据库会话。
        """
        self.db = db

    def create(self, reference: MessageReference) -> MessageReference:
        """创建消息引用并持久化。"""
        self.db.add(reference)
        self.db.commit()
        self.db.refresh(reference)
        return reference

    def create_many(self, references: list[MessageReference]) -> list[MessageReference]:
        """批量创建消息引用并持久化。

        参数:
            references: 待写入数据库的消息引用列表。

        返回:
            已刷新后的消息引用列表。
        """
        if not references:
            return []
        self.db.add_all(references)
        self.db.commit()
        for reference in references:
            self.db.refresh(reference)
        return references

    def list_by_message_id(self, message_id: int) -> list[MessageReference]:
        """查询某条消息对应的引用列表。"""
        statement = select(MessageReference).where(MessageReference.message_id == message_id).order_by(MessageReference.chunk_index.asc())
        return list(self.db.scalars(statement).all())
