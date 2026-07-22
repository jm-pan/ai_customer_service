from pydantic import BaseModel, Field


class KnowledgeDocumentListItem(BaseModel):
    """知识文档列表项。"""

    id: int
    file_name: str
    display_name: str
    route_id: str | None = None
    route_label: str
    file_type: str
    status: str
    chunk_count: int
    created_at: str
    error_summary: str | None = None


class KnowledgeDocumentListResponse(BaseModel):
    """知识文档列表响应。"""

    items: list[KnowledgeDocumentListItem]
    route_options: list[dict[str, str]] = Field(default_factory=list)


class KnowledgeMetadataPreviewResponse(BaseModel):
    """知识文档元数据预览响应。"""

    display_name: str
    route_id: str | None = None
    route_label: str
    assignment_strategy: str
