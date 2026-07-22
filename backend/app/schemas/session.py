from pydantic import BaseModel, Field

from app.schemas.chat import ChatReferenceItem


class SessionCreateRequest(BaseModel):
    """创建会话请求模型。"""

    title: str | None = Field(default=None, max_length=128)


class SessionItem(BaseModel):
    """会话列表项模型。"""

    id: int
    title: str
    message_count: int = 0
    last_user_message: str | None = None
    last_assistant_message: str | None = None
    last_message_at: str | None


class SessionMessageItem(BaseModel):
    """会话消息项模型。"""

    id: int
    role: str
    content: str
    intent: str | None = None
    intent_confidence: float | None = None
    intent_detail: str | None = None
    retrieval_status: str | None
    created_at: str
    references: list[ChatReferenceItem] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
    feedback_rating: str | None = None


class SessionDetailResponse(BaseModel):
    """会话详情响应模型。"""

    id: int
    title: str
    last_message_at: str | None
    messages: list[SessionMessageItem] = Field(default_factory=list)
