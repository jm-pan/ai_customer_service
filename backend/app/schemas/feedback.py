from pydantic import BaseModel, Field


class FeedbackCreateRequest(BaseModel):
    """反馈提交请求模型。"""

    message_id: int
    rating: str = Field(pattern="^(like|dislike)$")
    comment: str | None = Field(default=None, max_length=500)


class FeedbackResponse(BaseModel):
    """反馈响应模型。"""

    feedback_id: int | None = None
    message_id: int
    rating: str | None = None
    status: str
