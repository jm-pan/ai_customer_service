from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id, get_db
from app.models.message import Message
from app.models.message_reference import MessageReference
from app.models.session import Session as ChatSession
from app.repositories.feedback_repository import FeedbackRepository
from app.repositories.knowledge_document_repository import KnowledgeDocumentRepository
from app.repositories.message_reference_repository import MessageReferenceRepository
from app.repositories.message_repository import MessageRepository
from app.repositories.session_repository import SessionRepository
from app.schemas.chat import ChatReferenceItem
from app.schemas.session import SessionCreateRequest, SessionDetailResponse, SessionItem, SessionMessageItem
from app.services.suggestion_service import FollowUpSuggestionService

router = APIRouter()


@router.post("", response_model=dict[str, int | str])
async def create_session(
    payload: SessionCreateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> dict[str, int | str]:
    """创建会话。

    参数:
        payload: 创建会话请求体。
        user_id: 当前登录用户 ID。
        db: 数据库会话。

    返回:
        创建成功后的会话基础信息。
    """
    title = payload.title or "新会话"
    repository = SessionRepository(db)
    session = ChatSession(user_id=user_id, title=title)
    created = repository.create(session)
    return {"session_id": created.id, "title": created.title}


@router.get("", response_model=dict[str, object])
async def list_sessions(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """获取会话列表。

    参数:
        page: 页码。
        page_size: 每页条数。
        user_id: 当前登录用户 ID。
        db: 数据库会话。

    返回:
        带最近消息摘要的分页会话列表。
    """
    repository = SessionRepository(db)
    offset = (page - 1) * page_size
    sessions = repository.list_by_user(user_id=user_id, offset=offset, limit=page_size)
    session_ids = [session.id for session in sessions]
    latest_messages = repository.load_latest_messages_by_role(session_ids)
    message_counts = _load_message_counts(db, session_ids)
    return {
        "items": [
            SessionItem(
                id=session.id,
                title=session.title,
                message_count=message_counts.get(session.id, 0),
                last_user_message=latest_messages.get(session.id, {}).get("user"),
                last_assistant_message=latest_messages.get(session.id, {}).get("assistant"),
                last_message_at=session.last_message_at.isoformat() if session.last_message_at else None,
            )
            for session in sessions
        ],
        "page": page,
        "page_size": page_size,
    }


@router.get("/{session_id}", response_model=SessionDetailResponse)
async def get_session_detail(
    session_id: int,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> SessionDetailResponse:
    """获取会话详情。

    参数:
        session_id: 会话 ID。
        user_id: 当前登录用户 ID。
        db: 数据库会话。

    返回:
        会话详情响应，包含引用来源、追问建议和当前用户反馈状态。
    """
    session_repository = SessionRepository(db)
    session = session_repository.get_by_id_and_user(session_id=session_id, user_id=user_id)
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")

    message_repository = MessageRepository(db)
    reference_repository = MessageReferenceRepository(db)
    feedback_repository = FeedbackRepository(db)
    knowledge_repository = KnowledgeDocumentRepository(db)
    suggestion_service = FollowUpSuggestionService()
    messages = message_repository.list_by_session(session_id)
    feedback_by_message_id = {
        feedback.message_id: feedback.rating
        for feedback in feedback_repository.list_by_message_ids_and_user_id(
            user_id=user_id,
            message_ids=[message.id for message in messages if message.role == "assistant"],
        )
    }

    detail_messages: list[SessionMessageItem] = []
    for index, message in enumerate(messages):
        reference_items = _load_reference_items(message, reference_repository, knowledge_repository)
        previous_user_message = _find_previous_user_message(messages, index)
        suggestions = _build_suggestions(
            message=message,
            previous_user_message=previous_user_message,
            reference_items=reference_items,
            suggestion_service=suggestion_service,
        )
        detail_messages.append(
            SessionMessageItem(
                id=message.id,
                role=message.role,
                content=message.content,
                intent=message.intent,
                intent_confidence=message.intent_confidence,
                intent_detail=message.intent_detail,
                retrieval_status=message.retrieval_status,
                created_at=message.created_at.isoformat(),
                references=reference_items,
                suggestions=suggestions,
                feedback_rating=feedback_by_message_id.get(message.id),
            )
        )

    return SessionDetailResponse(
        id=session.id,
        title=session.title,
        last_message_at=session.last_message_at.isoformat() if session.last_message_at else None,
        messages=detail_messages,
    )


def _load_message_counts(db: Session, session_ids: list[int]) -> dict[int, int]:
    """批量统计会话消息数量。

    参数:
        db: 数据库会话。
        session_ids: 会话 ID 列表。

    返回:
        以会话 ID 为键的消息数量字典。
    """
    if not session_ids:
        return {}
    rows = db.execute(
        select(Message.session_id, func.count(Message.id))
        .where(Message.session_id.in_(session_ids))
        .group_by(Message.session_id)
    ).all()
    return {session_id: int(message_count or 0) for session_id, message_count in rows}


def _load_reference_items(
    message: Message,
    reference_repository: MessageReferenceRepository,
    knowledge_repository: KnowledgeDocumentRepository,
) -> list[ChatReferenceItem]:
    """加载助手消息的引用来源。

    参数:
        message: 当前消息实体。
        reference_repository: 消息引用仓储。
        knowledge_repository: 知识文档仓储。

    返回:
        可直接序列化的引用来源列表。
    """
    if message.role != "assistant":
        return []
    references = reference_repository.list_by_message_id(message.id)
    return [_build_reference_item(reference, knowledge_repository) for reference in references]


def _build_suggestions(
    message: Message,
    previous_user_message: Message | None,
    reference_items: list[ChatReferenceItem],
    suggestion_service: FollowUpSuggestionService,
) -> list[str]:
    """为历史助手回复补充追问建议。

    参数:
        message: 当前消息实体。
        previous_user_message: 当前助手回复之前最近一条用户消息。
        reference_items: 当前助手回复引用来源。
        suggestion_service: 追问建议生成服务。

    返回:
        最多三条追问建议；非助手消息或缺少用户问题时返回空列表。
    """
    if message.role != "assistant" or previous_user_message is None:
        return []
    return suggestion_service.build(
        question=previous_user_message.content,
        answer=message.content,
        intent=previous_user_message.intent,
        references=reference_items,
        retrieval_status=message.retrieval_status or "empty",
    )


def _build_reference_item(reference: MessageReference, knowledge_repository: KnowledgeDocumentRepository) -> ChatReferenceItem:
    """构造会话详情中的引用展示对象。

    参数:
        reference: 消息引用记录。
        knowledge_repository: 知识文档仓储，用于查找文档名称。

    返回:
        可直接返回给前端的引用对象。
    """
    knowledge_document = knowledge_repository.get_by_id(reference.document_id)
    return ChatReferenceItem(
        document_id=reference.document_id,
        document_name=knowledge_document.file_name if knowledge_document else "未知文档",
        chunk_id=reference.chunk_id,
        chunk_index=reference.chunk_index,
        snippet=reference.snippet,
        score=float(reference.score),
    )


def _find_previous_user_message(messages: list[Message], current_index: int) -> Message | None:
    """查找当前助手消息之前最近一条用户消息。

    参数:
        messages: 当前会话消息列表。
        current_index: 当前消息下标。

    返回:
        最近一条用户消息；找不到时返回 None。
    """
    for index in range(current_index - 1, -1, -1):
        previous_message = messages[index]
        if previous_message.role == "user":
            return previous_message
    return None
