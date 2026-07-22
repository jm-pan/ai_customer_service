from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.daily_usage_limit import DailyUsageLimit
from app.models.feedback import Feedback
from app.models.message import Message
from app.models.session import Session as ChatSession
from app.models.user import User
from app.schemas.admin import (
    AdminDashboardResponse,
    AdminFeedbackItem,
    AdminFeedbackSummary,
    AdminMetricSummary,
    AdminSessionDetailResponse,
    AdminSessionListItem,
    AdminSessionListResponse,
    AdminSessionMessageItem,
    AdminUsageTrendItem,
)


class AdminService:
    """管理后台数据聚合服务。

    说明:
        当前管理后台只做只读统计和会话审计，不修改业务数据。正式生产环境应继续接入角色权限、
        审计日志和更细粒度的数据范围控制。
    """

    def __init__(self, db: Session) -> None:
        """初始化管理后台服务。

        参数:
            db: 当前请求生命周期内的数据库会话。
        """
        self.db = db

    def build_dashboard(self) -> AdminDashboardResponse:
        """构造管理后台概览数据。

        返回:
            包含总体指标、反馈统计、问答量趋势、近期会话和近期反馈的响应对象。
        """
        return AdminDashboardResponse(
            metrics=self._build_metric_summary(),
            feedback_summary=self._build_feedback_summary(),
            usage_trend=self._build_usage_trend(days=14),
            recent_sessions=self.list_sessions(page=1, page_size=8).items,
            recent_feedbacks=self._list_recent_feedbacks(limit=8),
        )

    def list_sessions(self, page: int, page_size: int) -> AdminSessionListResponse:
        """分页查询全量会话记录。

        参数:
            page: 页码，从 1 开始。
            page_size: 每页条数。

        返回:
            面向管理后台展示的会话分页结果。
        """
        offset = (page - 1) * page_size
        total = int(self.db.scalar(select(func.count()).select_from(ChatSession)) or 0)
        message_stats = (
            select(
                Message.session_id.label("session_id"),
                func.count(Message.id).label("message_count"),
            )
            .group_by(Message.session_id)
            .subquery()
        )
        statement = (
            select(
                ChatSession,
                User,
                func.coalesce(message_stats.c.message_count, 0).label("message_count"),
            )
            .join(User, User.id == ChatSession.user_id)
            .outerjoin(message_stats, message_stats.c.session_id == ChatSession.id)
            .order_by(ChatSession.updated_at.desc(), ChatSession.id.desc())
            .offset(offset)
            .limit(page_size)
        )
        rows = self.db.execute(statement).all()
        sessions = [row[0] for row in rows]
        latest_messages = self._load_latest_messages_by_role([session.id for session in sessions])
        items = [
            self._build_session_list_item(
                session=row[0],
                user=row[1],
                message_count=int(row[2] or 0),
                latest_messages=latest_messages,
            )
            for row in rows
        ]
        return AdminSessionListResponse(items=items, page=page, page_size=page_size, total=total)

    def get_session_detail(self, session_id: int) -> AdminSessionDetailResponse | None:
        """查询任意用户会话详情。

        参数:
            session_id: 会话 ID。

        返回:
            管理后台会话详情；会话不存在时返回 None。
        """
        statement = select(ChatSession, User).join(User, User.id == ChatSession.user_id).where(ChatSession.id == session_id)
        row = self.db.execute(statement).first()
        if row is None:
            return None

        session = row[0]
        user = row[1]
        messages = list(
            self.db.scalars(
                select(Message)
                .where(Message.session_id == session_id)
                .order_by(Message.created_at.asc(), Message.id.asc())
            ).all()
        )
        return AdminSessionDetailResponse(
            id=session.id,
            title=session.title,
            user_id=user.id,
            user_nickname=user.nickname,
            user_identifier=self._format_user_identifier(user),
            created_at=session.created_at.isoformat(),
            last_message_at=session.last_message_at.isoformat() if session.last_message_at else None,
            messages=[
                AdminSessionMessageItem(
                    id=message.id,
                    role=message.role,
                    content=message.content,
                    intent=message.intent,
                    intent_confidence=message.intent_confidence,
                    intent_detail=message.intent_detail,
                    retrieval_status=message.retrieval_status,
                    latency_ms=message.latency_ms,
                    created_at=message.created_at.isoformat(),
                )
                for message in messages
            ],
        )

    def _build_metric_summary(self) -> AdminMetricSummary:
        """统计管理后台顶部基础指标。

        返回:
            用户数、会话数、消息数和反馈数。
        """
        return AdminMetricSummary(
            user_count=int(self.db.scalar(select(func.count()).select_from(User)) or 0),
            session_count=int(self.db.scalar(select(func.count()).select_from(ChatSession)) or 0),
            message_count=int(self.db.scalar(select(func.count()).select_from(Message)) or 0),
            feedback_count=int(self.db.scalar(select(func.count()).select_from(Feedback)) or 0),
        )

    def _build_feedback_summary(self) -> AdminFeedbackSummary:
        """聚合点赞、点踩和点踩率。

        返回:
            反馈统计汇总。
        """
        rows = self.db.execute(select(Feedback.rating, func.count(Feedback.id)).group_by(Feedback.rating)).all()
        counts = {str(rating): int(count) for rating, count in rows}
        like_count = counts.get("like", 0)
        dislike_count = counts.get("dislike", 0)
        total_count = like_count + dislike_count
        dislike_rate = round(dislike_count / total_count, 4) if total_count else 0.0
        return AdminFeedbackSummary(
            total_count=total_count,
            like_count=like_count,
            dislike_count=dislike_count,
            dislike_rate=dislike_rate,
        )

    def _build_usage_trend(self, days: int) -> list[AdminUsageTrendItem]:
        """按天聚合问答量趋势。

        参数:
            days: 统计最近多少天，包含今天。

        返回:
            补齐空日期后的趋势点列表。
        """
        end_date = date.today()
        start_date = end_date - timedelta(days=max(days - 1, 0))
        rows = self.db.execute(
            select(DailyUsageLimit.usage_date, func.sum(DailyUsageLimit.question_count))
            .where(DailyUsageLimit.usage_date >= start_date)
            .group_by(DailyUsageLimit.usage_date)
            .order_by(DailyUsageLimit.usage_date.asc())
        ).all()
        count_by_date = {usage_date: int(question_count or 0) for usage_date, question_count in rows}
        return [
            AdminUsageTrendItem(
                usage_date=(start_date + timedelta(days=index)).isoformat(),
                question_count=count_by_date.get(start_date + timedelta(days=index), 0),
            )
            for index in range(days)
        ]

    def _list_recent_feedbacks(self, limit: int) -> list[AdminFeedbackItem]:
        """查询近期反馈明细。

        参数:
            limit: 最大返回条数。

        返回:
            包含用户昵称和被反馈消息摘要的反馈列表。
        """
        statement = (
            select(Feedback, User, Message)
            .join(User, User.id == Feedback.user_id)
            .join(Message, Message.id == Feedback.message_id)
            .order_by(Feedback.created_at.desc(), Feedback.id.desc())
            .limit(limit)
        )
        return [
            AdminFeedbackItem(
                id=feedback.id,
                message_id=feedback.message_id,
                user_id=user.id,
                user_nickname=user.nickname,
                rating=feedback.rating,
                comment=feedback.comment,
                message_excerpt=self._truncate(message.content, limit=80),
                created_at=feedback.created_at.isoformat(),
            )
            for feedback, user, message in self.db.execute(statement).all()
        ]

    def _load_latest_messages_by_role(self, session_ids: list[int]) -> dict[int, dict[str, str]]:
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

    def _build_session_list_item(
        self,
        session: ChatSession,
        user: User,
        message_count: int,
        latest_messages: dict[int, dict[str, str]],
    ) -> AdminSessionListItem:
        """构造管理后台会话列表项。

        参数:
            session: 会话实体。
            user: 会话所属用户。
            message_count: 会话内消息总数。
            latest_messages: 按会话聚合的最近消息摘要。

        返回:
            可直接序列化给前端的会话列表项。
        """
        session_latest_messages = latest_messages.get(session.id, {})
        return AdminSessionListItem(
            id=session.id,
            title=session.title,
            user_id=user.id,
            user_nickname=user.nickname,
            user_identifier=self._format_user_identifier(user),
            message_count=message_count,
            last_user_message=session_latest_messages.get("user"),
            last_assistant_message=session_latest_messages.get("assistant"),
            created_at=session.created_at.isoformat(),
            last_message_at=session.last_message_at.isoformat() if session.last_message_at else None,
        )

    def _format_user_identifier(self, user: User) -> str:
        """生成管理后台展示用用户标识。

        参数:
            user: 用户实体。

        返回:
            优先返回邮箱，其次手机号，最后返回用户 ID。
        """
        return user.email or user.phone or f"用户 {user.id}"

    def _truncate(self, text: str, limit: int) -> str:
        """裁剪长文本摘要，避免管理后台表格被单条消息撑开。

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
