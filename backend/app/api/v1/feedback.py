from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user_id, get_db
from app.models.feedback import Feedback
from app.repositories.feedback_repository import FeedbackRepository
from app.schemas.feedback import FeedbackCreateRequest, FeedbackResponse

router = APIRouter()


@router.post("", response_model=FeedbackResponse)
async def submit_feedback(
    payload: FeedbackCreateRequest,
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> FeedbackResponse:
    """提交反馈。

    参数:
        payload: 反馈请求体。
        user_id: 当前登录用户 ID。
        db: 数据库会话。

    返回:
        反馈当前状态。重复点击同一按钮会取消，点击另一按钮会切换状态。
    """
    repository = FeedbackRepository(db)
    existing_items = repository.list_by_user_and_message(user_id=user_id, message_id=payload.message_id)
    existing = existing_items[0] if existing_items else None

    if existing and existing.rating == payload.rating:
        feedback_id = existing.id
        for feedback in existing_items:
            repository.delete(feedback)
        return FeedbackResponse(
            feedback_id=feedback_id,
            message_id=payload.message_id,
            rating=None,
            status="deleted",
        )

    if existing:
        for duplicate_feedback in existing_items[1:]:
            repository.delete(duplicate_feedback)
        existing.rating = payload.rating
        existing.comment = payload.comment
        updated = repository.update(existing)
        return FeedbackResponse(
            feedback_id=updated.id,
            message_id=payload.message_id,
            rating=updated.rating,
            status="updated",
        )

    feedback = Feedback(
        user_id=user_id,
        message_id=payload.message_id,
        rating=payload.rating,
        comment=payload.comment,
    )
    created = repository.create(feedback)
    return FeedbackResponse(
        feedback_id=created.id,
        message_id=payload.message_id,
        rating=created.rating,
        status="created",
    )
