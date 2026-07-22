from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.message import Message
from app.models.session import Session as ChatSession


class SessionRepository:
    """会话数据访问层。"""

    def __init__(self, db: Session) -> None:
        """初始化会话仓储。

        参数:
            db: 当前请求生命周期内的数据库会话。
        """
        self.db = db

    def create(self, session: ChatSession) -> ChatSession:
        """创建会话并持久化。"""
        self.db.add(session)
        self.db.commit()
        self.db.refresh(session)
        return session

    def list_by_user(self, user_id: int, offset: int, limit: int) -> list[ChatSession]:
        """分页查询用户会话列表。"""
        statement = select(ChatSession).where(ChatSession.user_id == user_id).order_by(ChatSession.updated_at.desc()).offset(offset).limit(limit)
        return list(self.db.scalars(statement).all())

    def get_by_id_and_user(self, session_id: int, user_id: int) -> ChatSession | None:
        """按会话 ID 和用户 ID 查询会话。"""
        statement = select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user_id)
        return self.db.scalar(statement)

    def touch(self, session_id: int) -> None:
        """刷新会话最近活跃时间。

        参数:
            session_id: 会话 ID。
        """
        session = self.db.get(ChatSession, session_id)
        if session is None:
            return
        self.db.add(session)
        session.last_message_at = datetime.now()
        self.db.commit()

    def load_latest_messages_by_role(self, session_ids: list[int]) -> dict[int, dict[str, str]]:
        """批量加载每个会话最近一条用户消息和助手消息。

        参数:
            session_ids: 需要查询的会话 ID 列表。

        返回:
            以会话 ID 为键、角色摘要为值的字典。
        """
        if not session_ids:
            return {}

        messages = list(
            self.db.scalars(
                select(Message)
                .where(Message.session_id.in_(session_ids), Message.role.in_(["user", "assistant"]))
                .order_by(Message.session_id.asc(), Message.created_at.desc(), Message.id.desc())
            ).all()
        )
        latest_messages: dict[int, dict[str, str]] = {}
        for message in messages:
            session_messages = latest_messages.setdefault(message.session_id, {})
            if message.role in session_messages:
                continue
            session_messages[message.role] = self._truncate(message.content, limit=90)
        return latest_messages

    def _truncate(self, text: str, limit: int) -> str:
        """裁剪长文本摘要，避免会话列表被单条消息撑开。

        参数:
            text: 原始文本。
            limit: 最大保留字符数。

        返回:
            裁剪后的摘要文本。
        """
        normalized = " ".join(text.split())
        if len(normalized) <= limit:
            return normalized
        return f"{normalized[:limit]}..."
