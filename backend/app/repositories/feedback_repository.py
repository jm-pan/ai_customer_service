from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.feedback import Feedback


class FeedbackRepository:
    """反馈数据访问层。"""

    def __init__(self, db: Session) -> None:
        """初始化反馈仓储。

        参数:
            db: 当前请求生命周期内的数据库会话。
        """
        self.db = db

    def create(self, feedback: Feedback) -> Feedback:
        """创建反馈并持久化。"""
        self.db.add(feedback)
        self.db.commit()
        self.db.refresh(feedback)
        return feedback

    def get_by_user_and_message(self, user_id: int, message_id: int) -> Feedback | None:
        """按用户和消息查询单条反馈。

        参数:
            user_id: 用户 ID。
            message_id: 消息 ID。

        返回:
            找到则返回反馈实体，否则返回 None。
        """
        statement = select(Feedback).where(Feedback.user_id == user_id, Feedback.message_id == message_id)
        return self.db.scalar(statement)

    def list_by_user_and_message(self, user_id: int, message_id: int) -> list[Feedback]:
        """按用户和消息查询全部反馈记录。

        参数:
            user_id: 用户 ID。
            message_id: 消息 ID。

        返回:
            反馈记录列表；用于收敛历史重复数据。
        """
        statement = (
            select(Feedback)
            .where(Feedback.user_id == user_id, Feedback.message_id == message_id)
            .order_by(Feedback.created_at.asc(), Feedback.id.asc())
        )
        return list(self.db.scalars(statement).all())

    def update(self, feedback: Feedback) -> Feedback:
        """保存反馈实体的当前修改。

        参数:
            feedback: 已修改的反馈实体。

        返回:
            已刷新后的反馈实体。
        """
        self.db.add(feedback)
        self.db.commit()
        self.db.refresh(feedback)
        return feedback

    def delete(self, feedback: Feedback) -> None:
        """删除反馈实体。

        参数:
            feedback: 待删除的反馈实体。
        """
        self.db.delete(feedback)
        self.db.commit()

    def list_by_message_ids_and_user_id(self, user_id: int, message_ids: list[int]) -> list[Feedback]:
        """按消息 ID 列表和用户 ID 查询反馈集合。

        参数:
            user_id: 用户 ID。
            message_ids: 会话中需要查询反馈状态的消息 ID 列表。

        返回:
            对应的反馈实体列表。
        """
        if not message_ids:
            return []
        statement = select(Feedback).where(Feedback.user_id == user_id, Feedback.message_id.in_(message_ids))
        return list(self.db.scalars(statement).all())
