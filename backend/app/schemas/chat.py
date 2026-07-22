from pydantic import BaseModel, Field


class ChatStreamRequest(BaseModel):
    """问答流式请求模型。"""

    session_id: int
    question: str = Field(min_length=1, max_length=500)


class ChatReferenceItem(BaseModel):
    """问答引用来源模型。"""

    document_id: int
    document_name: str
    chunk_id: str
    chunk_index: int
    snippet: str
    score: float


class ChatStreamResponse(BaseModel):
    """问答流式结果模型。"""

    session_id: int
    message_id: int
    delta: str | None = None
