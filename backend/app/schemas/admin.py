from pydantic import BaseModel, Field


class AdminMetricSummary(BaseModel):
    """管理后台顶部指标模型。"""

    user_count: int
    session_count: int
    message_count: int
    feedback_count: int


class AdminFeedbackSummary(BaseModel):
    """反馈统计汇总模型。"""

    total_count: int
    like_count: int
    dislike_count: int
    dislike_rate: float


class AdminUsageTrendItem(BaseModel):
    """每日问答量趋势点模型。"""

    usage_date: str
    question_count: int


class AdminSessionListItem(BaseModel):
    """管理后台会话列表项模型。"""

    id: int
    title: str
    user_id: int
    user_nickname: str
    user_identifier: str
    message_count: int
    last_user_message: str | None
    last_assistant_message: str | None
    created_at: str
    last_message_at: str | None


class AdminSessionMessageItem(BaseModel):
    """管理后台会话消息项模型。"""

    id: int
    role: str
    content: str
    intent: str | None = None
    intent_confidence: float | None = None
    intent_detail: str | None = None
    retrieval_status: str | None = None
    latency_ms: int | None = None
    created_at: str


class AdminSessionDetailResponse(BaseModel):
    """管理后台会话详情模型。"""

    id: int
    title: str
    user_id: int
    user_nickname: str
    user_identifier: str
    created_at: str
    last_message_at: str | None
    messages: list[AdminSessionMessageItem] = Field(default_factory=list)


class AdminFeedbackItem(BaseModel):
    """管理后台反馈列表项模型。"""

    id: int
    message_id: int
    user_id: int
    user_nickname: str
    rating: str
    comment: str | None
    message_excerpt: str
    created_at: str


class AdminSessionListResponse(BaseModel):
    """管理后台会话分页响应模型。"""

    items: list[AdminSessionListItem] = Field(default_factory=list)
    page: int
    page_size: int
    total: int


class AdminDashboardResponse(BaseModel):
    """管理后台概览响应模型。"""

    metrics: AdminMetricSummary
    feedback_summary: AdminFeedbackSummary
    usage_trend: list[AdminUsageTrendItem] = Field(default_factory=list)
    recent_sessions: list[AdminSessionListItem] = Field(default_factory=list)
    recent_feedbacks: list[AdminFeedbackItem] = Field(default_factory=list)
